"""Run against a local Vite preview with Playwright WebKit installed."""
import json
from pathlib import Path

from playwright.sync_api import Page, Route, sync_playwright


BASE = "http://127.0.0.1:18656"
ROOT = Path(__file__).resolve().parents[2]


def check_width(page: Page, width: int) -> None:
    actual = page.evaluate("document.documentElement.scrollWidth")
    assert actual <= width + 1, f"{page.url} needs {actual}px at {width}px"


def run() -> None:
    menus = json.loads((ROOT / "backend/app/scripts/initialize/data/system_menu.json").read_text("utf-8"))
    responses = {
        "system/role/list": [{"id": 1, "name": "测试角色", "available": True, "order": 1}],
        "system/position/list": [{"id": 1, "name": "测试岗位", "available": True, "order": 1}],
        "system/user/list": [{"id": 4, "name": "列表测试", "username": "sample", "dept_name": "开发部",
                              "available": True, "email": "sample@example.test"}],
        "system/auth/config": {"captcha_enabled": False},
        "system/auth/login": {"access_token": "fixture", "refresh_token": "fixture"},
        "system/user/current/info": {
            "username": "fixture", "name": "测试员工", "id": 1, "roles": [], "positions": [], "menus": menus,
        },
    }

    def fixture(route: Route) -> None:
        key = route.request.url.partition("/api/")[2].split("?")[0]
        route.fulfill(json={"code": 200, "data": responses.get(key, []), "total": 0})

    with sync_playwright() as playwright:
        browser = playwright.webkit.launch()
        for width in (320, 390, 430):
            page = browser.new_page(viewport={"width": width, "height": 820}, is_mobile=True, has_touch=True)
            page.route("**/api/**", fixture)
            page.goto(f"{BASE}/dashboard/workplace")
            page.locator("input[autocomplete=username]").fill("fixture")
            check_width(page, width)
            assert page.evaluate("!document.dispatchEvent(new Event('gesturestart', {cancelable:true}))")
            page.locator("input[autocomplete=current-password]").fill("fixture")
            page.locator("button[type=submit]").tap()
            page.get_by_text("任务分配", exact=True).wait_for()
            check_width(page, width)
            page.get_by_role("button", name="分配任务").tap()
            page.get_by_role("dialog").wait_for()
            check_width(page, width)
            for path, label in (
                ("/profile", "基本设置"), ("/chat", "添加联系人"), ("/system/user", "用户管理"),
                ("/system/role", "角色管理"), ("/system/position", "岗位管理"),
                ("/system/dept", "部门管理"), ("/system/menu", "菜单管理"),
            ):
                page.goto(BASE + path)
                page.get_by_text(label, exact=True).last.wait_for()
                check_width(page, width)
                if path in ("/system/role", "/system/position"):
                    row = page.locator("tr.ant-table-row").first
                    row.locator(".record-title").wait_for()
                    assert row.locator("[data-label]").evaluate_all(
                        "cells => cells.every(el => getComputedStyle(el).textAlign === 'left')"
                    )
                    assert row.locator('[data-label="排序"]').count() == 0
                if path == "/system/user":
                    row = page.locator("tr.ant-table-row").filter(has_text="列表测试")
                    row.locator(".record-title").wait_for()
                    assert row.evaluate("el => getComputedStyle(el).flexDirection") == "column"
                    row.get_by_role("checkbox").check()
                    row.get_by_text("查看", exact=True).tap()
                    page.get_by_role("dialog").get_by_text("sample@example.test").wait_for()
            page.close()
            print(f"{width}px OK")
        browser.close()


if __name__ == "__main__":
    run()
