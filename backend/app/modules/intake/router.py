from typing import Optional

from fastapi import APIRouter, BackgroundTasks, Depends, File, Form, Path, Query, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel
from sqlalchemy import func, select

from app.core.config import settings
from app.core.dependencies import AuthPermission
from app.modules.common import AnyPermission, bad_request, has_permission, not_found
from app.modules.intake import service, vision
from app.modules.intake.models import IntakeImage, IntakeJob
from app.modules.purchase.service import QUERY as RECEIPT_QUERY
from app.schemas.system import Auth
from app.utils.response import SuccessResponse


router = APIRouter(tags=["智能进货"])
use_access = AuthPermission([service.USE])


class DraftInput(BaseModel):
    draft: dict


class GenerateInput(BaseModel):
    draft: dict
    confirm: bool = False


async def _job(auth: Auth, job_id: int, lock: bool = False) -> IntakeJob:
    job = await auth.session.get(IntakeJob, job_id, with_for_update=lock, populate_existing=lock)
    if job is None:
        raise not_found("识别记录不存在")
    return job


@router.get("/status", summary="识别服务状态与当前账号能力")
async def status(auth: Auth = Depends(use_access)):
    return SuccessResponse({
        "configured": vision.configured(), "model": settings.AI_VISION_MODEL,
        "daily_limit": settings.AI_INTAKE_DAILY_LIMIT, "used_today": await service.used_today(auth.session),
        "max_images": service.MAX_IMAGES, **service.abilities(auth),
    })


@router.get("/jobs", summary="识别记录列表")
async def list_jobs(
    status: Optional[str] = None, mine: bool = False,
    page: int = Query(1, ge=1), page_size: int = Query(20, ge=1, le=100),
    auth: Auth = Depends(use_access),
):
    conditions = []
    if status:
        conditions.append(IntakeJob.status == status)
    if mine:
        conditions.append(IntakeJob.creator_id == auth.user.id)
    total = await auth.session.scalar(select(func.count()).select_from(IntakeJob).where(*conditions))
    jobs = list(await auth.session.scalars(
        select(IntakeJob).where(*conditions).order_by(IntakeJob.id.desc()).offset((page - 1) * page_size).limit(page_size)
    ))
    return SuccessResponse({"total": total, "items": await service.summaries(auth, jobs)})


@router.post("/jobs", summary="上传单据照片开始识别，或创建手动录入记录")
async def create_job(
    background: BackgroundTasks,
    files: list[UploadFile] = File(default=[]),
    manual: bool = Form(default=False),
    auth: Auth = Depends(use_access),
):
    contents = []
    for upload in files:
        content = await upload.read(service.MAX_UPLOAD_BYTES + 1)
        if content:
            contents.append(content)
    job = await service.create_job(auth, contents, manual)
    if job.status == "recognizing":
        background.add_task(service.run_recognition, job.id)
    return SuccessResponse(await service.detail(auth, job), msg="已开始识别" if not manual else "已创建")


@router.get("/jobs/{job_id}", summary="识别记录详情")
async def get_job(job_id: int = Path(gt=0), auth: Auth = Depends(use_access)):
    return SuccessResponse(await service.detail(auth, await _job(auth, job_id)))


@router.post("/jobs/{job_id}/recognize", summary="重新识别")
async def recognize_again(background: BackgroundTasks, job_id: int = Path(gt=0), auth: Auth = Depends(use_access)):
    job = await service.retry(auth, await _job(auth, job_id, lock=True))
    background.add_task(service.run_recognition, job.id)
    return SuccessResponse(await service.detail(auth, job), msg="已开始识别")


@router.put("/jobs/{job_id}/draft", summary="保存核对中的草稿")
async def save_draft(data: DraftInput, job_id: int = Path(gt=0), auth: Auth = Depends(use_access)):
    job = await _job(auth, job_id, lock=True)
    await service.save_draft(auth, job, data.draft)
    return SuccessResponse(await service.detail(auth, job), msg="已保存")


@router.post("/jobs/{job_id}/generate", summary="生成采购收货单（可直接确认入库）")
async def generate(data: GenerateInput, job_id: int = Path(gt=0), auth: Auth = Depends(use_access)):
    job = await _job(auth, job_id, lock=True)
    result = await service.generate(auth, job, data.draft, data.confirm)
    message = "已生成收货单并确认入库" if result["confirmed"] else "已生成收货单草稿"
    return SuccessResponse({**result, "job": await service.detail(auth, job)}, msg=message)


@router.delete("/jobs/{job_id}", summary="取消识别记录")
async def cancel(job_id: int = Path(gt=0), auth: Auth = Depends(use_access)):
    job = await _job(auth, job_id, lock=True)
    if job.status == "done":
        raise bad_request("已生成收货单的记录不能取消")
    job.status = "cancelled"
    await auth.session.flush()
    return SuccessResponse(await service.detail(auth, job), msg="已取消")


@router.get("/jobs/{job_id}/images/{image_id}", summary="读取单据照片")
async def get_image(
    job_id: int = Path(gt=0), image_id: int = Path(gt=0),
    auth: Auth = Depends(AnyPermission([service.USE, RECEIPT_QUERY])),
):
    job = await _job(auth, job_id)
    if not has_permission(auth, service.USE) and job.receipt_id is None:
        raise not_found("照片不存在")
    image = await auth.session.scalar(select(IntakeImage).where(IntakeImage.id == image_id, IntakeImage.job_id == job_id))
    if image is None:
        raise not_found("照片不存在")
    path = service.image_path(image)
    if not path.is_file():
        raise not_found("照片文件已丢失")
    return FileResponse(path, media_type="image/jpeg", headers={"Cache-Control": "private, max-age=86400"})


@router.get("/receipts/{receipt_id}/source", summary="收货单对应的原始照片")
async def receipt_source(receipt_id: int = Path(gt=0), auth: Auth = Depends(AnyPermission([service.USE, RECEIPT_QUERY]))):
    job = await auth.session.scalar(select(IntakeJob).where(IntakeJob.receipt_id == receipt_id))
    if job is None:
        return SuccessResponse(None)
    images = list(await auth.session.scalars(
        select(IntakeImage.id).where(IntakeImage.job_id == job.id).order_by(IntakeImage.page_no)
    ))
    return SuccessResponse({"job_id": job.id, "no": job.no, "images": images})
