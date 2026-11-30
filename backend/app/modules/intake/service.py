"""智能进货：保存照片、后台识别、核对草稿、生成采购收货单（可直接入库）。"""

import asyncio
import hashlib
import io
from datetime import date, datetime, timezone
from decimal import Decimal
from pathlib import Path
from typing import Optional
from uuid import uuid4

from PIL import Image, ImageOps, UnidentifiedImageError
from sqlalchemy import func, select, text, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.database import session_connect
from app.modules.basedata.models import Goods, Partner, Unit, Warehouse
from app.modules.basedata.service import create_goods, create_supplier, find_or_create_unit
from app.modules.common import bad_request, conflict, forbidden, has_permission, next_number, not_found, today_period
from app.modules.documents import iso, user_names
from app.modules.intake.matching import blank_draft, build_draft
from app.modules.intake.models import IntakeImage, IntakeJob, IntakeUsage
from app.modules.intake.schema import RecognitionError
from app.modules.intake.validation import draft_issues
from app.modules.intake import vision
from app.modules.purchase import service as purchase
from app.modules.purchase.models import Receipt
from app.schemas.system import Auth


USE = "intake:job:use"
CREATE_MASTER = "intake:job:create_master"
MAX_IMAGES = 5
MAX_UPLOAD_BYTES = 10 * 1024 * 1024
MAX_SIDE = 2048
STATUS_LABELS = {
    "recognizing": "识别中", "review": "待核对", "done": "已生成", "failed": "识别失败", "cancelled": "已取消",
}

# 后台识别使用独立会话；测试可替换为临时库的会话。
session_factory = session_connect


def _now() -> datetime:
    return datetime.now(timezone.utc)


def abilities(auth: Auth) -> dict:
    return {
        "show_price": has_permission(auth, purchase.PRICE),
        "can_create_master": has_permission(auth, CREATE_MASTER),
        "can_create_receipt": has_permission(auth, purchase.CREATE),
        "can_confirm": has_permission(auth, purchase.CONFIRM),
    }


# ---------------------------------------------------------------------- 照片

def _normalize_image(content: bytes) -> tuple[bytes, int, int]:
    """统一转成长边不超过 2048 的 JPEG，按 EXIF 摆正方向并去掉元数据。"""

    try:
        with Image.open(io.BytesIO(content)) as image:
            image = ImageOps.exif_transpose(image)
            image = image.convert("RGB")
            image.thumbnail((MAX_SIDE, MAX_SIDE))
            buffer = io.BytesIO()
            image.save(buffer, format="JPEG", quality=85, optimize=True)
            return buffer.getvalue(), image.width, image.height
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError):
        raise bad_request("无法读取照片，请上传 JPG、PNG 或 WebP 图片")


def _storage_root() -> Path:
    return Path(settings.INTAKE_DATA_DIR)


async def store_images(session: AsyncSession, job: IntakeJob, files: list[bytes]) -> None:
    now = _now()
    folder = _storage_root() / f"{now:%Y}" / f"{now:%m}"
    await asyncio.to_thread(folder.mkdir, parents=True, exist_ok=True)
    for page_no, content in enumerate(files, start=1):
        data, width, height = await asyncio.to_thread(_normalize_image, content)
        relative = Path(f"{now:%Y}") / f"{now:%m}" / f"{uuid4().hex}.jpg"
        await asyncio.to_thread((_storage_root() / relative).write_bytes, data)
        session.add(IntakeImage(
            job_id=job.id, page_no=page_no, path=str(relative), size=len(data),
            sha256=hashlib.sha256(data).hexdigest(), width=width, height=height,
        ))
    await session.flush()


def image_path(image: IntakeImage) -> Path:
    root = _storage_root().resolve()
    path = (root / image.path).resolve()
    if root not in path.parents:
        raise not_found("照片不存在")
    return path


# ---------------------------------------------------------------------- 用量

async def used_today(session: AsyncSession) -> int:
    return await session.scalar(select(IntakeUsage.count).where(IntakeUsage.day == func.current_date())) or 0


async def _check_quota(session: AsyncSession) -> None:
    if not vision.configured():
        raise bad_request("尚未配置识别服务，请联系管理员在部署配置中填写 AI_VISION_API_KEY 与 AI_VISION_MODEL")
    # 串行检查，避免并发上传同时越过每日上限
    await session.execute(text("SELECT pg_advisory_xact_lock(hashtext('intake_quota'))"))
    if await used_today(session) >= settings.AI_INTAKE_DAILY_LIMIT:
        raise bad_request(f"今天的识别次数已达上限（{settings.AI_INTAKE_DAILY_LIMIT} 次），明天再试或手动录入")
    await session.execute(text(
        "INSERT INTO intake_usage (day, count) VALUES (current_date, 1) "
        "ON CONFLICT (day) DO UPDATE SET count = intake_usage.count + 1"
    ))


# ---------------------------------------------------------------------- 识别记录

async def create_job(auth: Auth, files: list[bytes], manual: bool) -> IntakeJob:
    session = auth.session
    if manual:
        if files:
            raise bad_request("手动录入不需要上传照片")
    else:
        if not files:
            raise bad_request("请上传单据照片")
        if len(files) > MAX_IMAGES:
            raise bad_request(f"一次最多上传 {MAX_IMAGES} 张照片")
        if any(len(content) > MAX_UPLOAD_BYTES for content in files):
            raise bad_request("单张照片不能超过 10MB")
        await _check_quota(session)
    job = IntakeJob(
        no=await next_number(session, "ZN", today_period()), creator_id=auth.user.id,
        status="review" if manual else "recognizing", attempts=0 if manual else 1,
        draft=blank_draft(await _last_warehouse(session, auth.user.id)) if manual else None,
    )
    session.add(job)
    await session.flush()
    if files:
        await store_images(session, job, files)
    return job


async def retry(auth: Auth, job: IntakeJob) -> IntakeJob:
    if job.status not in ("failed", "review"):
        raise conflict("当前状态不能重新识别")
    images = await auth.session.scalar(select(func.count()).select_from(IntakeImage).where(IntakeImage.job_id == job.id))
    if not images:
        raise bad_request("手动录入的记录没有照片，不能识别")
    await _check_quota(auth.session)
    job.status, job.error, job.attempts = "recognizing", None, job.attempts + 1
    await auth.session.flush()
    return job


async def _last_warehouse(session: AsyncSession, user_id: int) -> Optional[int]:
    return await session.scalar(select(Receipt.warehouse_id).where(Receipt.creator_id == user_id).order_by(Receipt.id.desc()).limit(1))


async def run_recognition(job_id: int) -> None:
    """在响应返回后执行；识别较慢（10–60 秒），期间不占用请求事务。"""

    async with session_factory() as session:
        async with session.begin():
            job = await session.get(IntakeJob, job_id)
            if job is None or job.status != "recognizing":
                return
            images = list(await session.scalars(select(IntakeImage).where(IntakeImage.job_id == job_id).order_by(IntakeImage.page_no)))
            creator_id = job.creator_id
    try:
        contents = [await asyncio.to_thread(image_path(image).read_bytes) for image in images]
        result = await vision.recognize(contents)
        error = None
    except RecognitionError as failure:
        result, error = None, failure
    except OSError:
        result, error = None, RecognitionError("照片文件读取失败")
    async with session_factory() as session:
        async with session.begin():
            job = await session.get(IntakeJob, job_id, with_for_update=True)
            if job is None or job.status != "recognizing":
                return
            job.recognized_at = _now()
            if error is not None:
                job.status, job.error = "failed", str(error)[:500]
                job.raw_output = getattr(error, "raw", None)
                return
            job.status, job.error = "review", None
            job.model, job.latency_ms, job.tokens = result.model[:100], result.latency_ms, result.tokens
            job.raw_output, job.recognized = result.raw, result.result
            job.draft = await build_draft(session, result.result, await _last_warehouse(session, creator_id))


async def fail_interrupted_jobs() -> int:
    async with session_factory() as session:
        async with session.begin():
            result = await session.execute(update(IntakeJob).where(IntakeJob.status == "recognizing").values(
                status="failed", error="服务重启，识别未完成，请重新识别",
            ))
            return result.rowcount or 0


# ---------------------------------------------------------------------- 展示

def _strip_prices(draft: Optional[dict]) -> Optional[dict]:
    if draft is None:
        return None
    return {**draft, "recognized_total": None, "lines": [
        {**line, "unit_price": None, "recognized_amount": None,
         "warnings": [item for item in line.get("warnings", []) if "单价" not in item and "金额" not in item]}
        for line in draft.get("lines", [])
    ], "warnings": [item for item in draft.get("warnings", []) if "合计" not in item]}


async def summaries(auth: Auth, jobs: list[IntakeJob]) -> list[dict]:
    users = await user_names(auth.session, [job.creator_id for job in jobs])
    receipts = {}
    ids = [job.receipt_id for job in jobs if job.receipt_id]
    if ids:
        receipts = dict((await auth.session.execute(select(Receipt.id, Receipt.no).where(Receipt.id.in_(ids)))).all())
    counts = dict((await auth.session.execute(
        select(IntakeImage.job_id, func.count()).where(IntakeImage.job_id.in_([job.id for job in jobs])).group_by(IntakeImage.job_id)
    )).all()) if jobs else {}
    return [{
        "id": job.id, "no": job.no, "status": job.status, "status_label": STATUS_LABELS.get(job.status, job.status),
        "creator": users.get(job.creator_id), "created_at": iso(job.created_at), "image_count": counts.get(job.id, 0),
        "supplier": ((job.draft or {}).get("partner") or {}).get("recognized"),
        "line_count": len((job.draft or {}).get("lines") or []),
        "receipt": {"id": job.receipt_id, "no": receipts.get(job.receipt_id)} if job.receipt_id else None,
        "error": job.error,
    } for job in jobs]


async def detail(auth: Auth, job: IntakeJob) -> dict:
    images = list(await auth.session.scalars(select(IntakeImage).where(IntakeImage.job_id == job.id).order_by(IntakeImage.page_no)))
    flags = abilities(auth)
    return {
        **(await summaries(auth, [job]))[0],
        **flags,
        "model": job.model, "latency_ms": job.latency_ms, "tokens": job.tokens,
        "images": [{"id": image.id, "page_no": image.page_no, "width": image.width, "height": image.height} for image in images],
        "draft": job.draft if flags["show_price"] else _strip_prices(job.draft),
    }


# ---------------------------------------------------------------------- 核对与生成

def _merge_hidden_prices(saved: Optional[dict], incoming: dict) -> dict:
    """没有价格权限的员工保存草稿时，保留识别出的单价（他们看不到，也不会被清空）。"""

    old_lines = {line.get("key"): line for line in (saved or {}).get("lines", [])}
    lines = []
    for line in incoming.get("lines", []):
        old = old_lines.get(line.get("key")) or {}
        lines.append({**line, "unit_price": old.get("unit_price"), "recognized_amount": old.get("recognized_amount")})
    return {**incoming, "lines": lines, "recognized_total": (saved or {}).get("recognized_total")}


MAX_DRAFT_BYTES = 256 * 1024


def _check_draft_shape(draft: dict) -> None:
    """草稿来自前端，结构不对时给出 400，而不是在校验中途出错。"""

    import json

    if len(json.dumps(draft, ensure_ascii=False).encode()) > MAX_DRAFT_BYTES:
        raise bad_request("草稿内容过大")
    partner = draft.get("partner")
    lines = draft.get("lines")
    if not isinstance(partner, dict) or not isinstance(partner.get("new") or {}, dict) or not isinstance(lines, list) \
            or len(lines) > 200 or not all(isinstance(line, dict) and isinstance(line.get("goods"), dict)
                                           and isinstance(line["goods"].get("new") or {}, dict) for line in lines):
        raise bad_request("草稿格式不正确，请刷新页面后重试")


async def save_draft(auth: Auth, job: IntakeJob, draft: dict) -> None:
    _check_draft_shape(draft)
    if job.status != "review":
        raise conflict("只有待核对的记录可以修改")
    if not has_permission(auth, purchase.PRICE):
        draft = _merge_hidden_prices(job.draft, draft)
    job.draft = draft
    await auth.session.flush()


async def _masters(session: AsyncSession) -> dict:
    return {
        "partners": {item.id: item for item in await session.scalars(select(Partner).where(Partner.available.is_(True)))},
        "goods": {item.id: item for item in await session.scalars(select(Goods).where(Goods.available.is_(True)))},
        "units": {item.id: item for item in await session.scalars(select(Unit).where(Unit.available.is_(True)))},
        "warehouses": {item.id: item for item in await session.scalars(select(Warehouse).where(Warehouse.available.is_(True)))},
    }


async def generate(auth: Auth, job: IntakeJob, draft: dict, confirm: bool) -> dict:
    session = auth.session
    if job.status == "done" and job.receipt_id:  # 重复提交返回同一张单
        receipt = await session.get(Receipt, job.receipt_id)
        return {"receipt_id": receipt.id, "receipt_no": receipt.no, "confirmed": receipt.status != "draft", "created": []}
    if job.status != "review":
        raise conflict("只有待核对的记录可以生成收货单")
    _check_draft_shape(draft)
    flags = abilities(auth)
    if not flags["can_create_receipt"]:
        raise forbidden("需要「录入收货单」权限才能生成收货单")
    if confirm and not flags["can_confirm"]:
        raise forbidden("需要「确认收货」权限才能直接入库")
    if not flags["show_price"]:
        draft = _merge_hidden_prices(job.draft, draft)
    # 并发生成同名资料时串行处理，避免重复新建
    await session.execute(text("SELECT pg_advisory_xact_lock(hashtext('intake_masters'))"))
    masters = await _masters(session)
    issues = draft_issues(draft, confirm=confirm, show_price=flags["show_price"],
                          can_create_master=flags["can_create_master"], **masters)
    if issues:
        raise bad_request(f"还有 {len(issues)} 项需要处理：" + "；".join(item["message"] for item in issues[:3]))

    note = f"由智能进货 {job.no} 创建"
    created = []
    partner = draft["partner"]
    if partner["mode"] == "new":
        new = partner["new"]
        existing = next((item for item in masters["partners"].values()
                         if item.name == new["name"].strip() and item.is_supplier), None)
        record = existing or await create_supplier(
            session, new["name"], new.get("contact"), new.get("phone"), new.get("address"), note,
        )
        if existing is None:
            created.append(f"供应商 {record.name}（{record.code}）")
        partner_id = record.id
    else:
        record = masters["partners"][partner["id"]]
        if not record.is_supplier:
            record.is_supplier = True
            created.append(f"将 {record.name} 设为供应商")
        partner_id = record.id

    lines = []
    for line in draft["lines"]:
        goods = line["goods"]
        if goods["mode"] == "new":
            new = goods["new"]
            unit = masters["units"].get(new.get("unit_id")) or await find_or_create_unit(session, new["unit_name"])
            same = next((item for item in masters["goods"].values() if item.name == new["name"].strip()
                         and (item.spec or "") == (new.get("spec") or "").strip() and item.unit_id == unit.id), None)
            record = same or await create_goods(session, new["name"], new.get("spec"), unit.id, note)
            if same is None:
                masters["goods"][record.id] = record
                created.append(f"商品 {record.name}（{record.code}）")
            goods_id = record.id
        else:
            goods_id = goods["id"]
        price = line.get("unit_price") if flags["show_price"] else None
        lines.append(purchase.LineInput(
            goods_id=goods_id, quantity=Decimal(str(line["quantity"])),
            unit_price=Decimal(str(price)) if price not in (None, "") else None,
        ))

    description = "；".join(part for part in ((draft.get("description") or "").strip(), note) if part)[:1000]
    receipt = await purchase.create_draft(auth, purchase.ReceiptInput(
        partner_id=partner_id, warehouse_id=draft["warehouse_id"],
        business_date=date.fromisoformat(draft["business_date"]), description=description, lines=lines,
    ))
    confirmed = await purchase.confirm(auth, receipt) if confirm else False
    job.status, job.receipt_id, job.draft = "done", receipt.id, draft
    await session.flush()
    return {"receipt_id": receipt.id, "receipt_no": receipt.no, "confirmed": confirmed, "created": created}
