"""Серверные представления и справочники форм."""

from typing import Any

from fastapi import APIRouter, Depends, FastAPI, HTTPException, Query, Request
from fastapi.responses import JSONResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.database import get_db
from app.dependencies import allowed, auth, get_current_user, permissions, resolve
from app.services.crud import authorize, fetch, listing
from generated import domain, entities

templates = Jinja2Templates(directory=["app/templates", "generated/templates"])
router = APIRouter(include_in_schema=False)
tables = {e["table_name"]: e for e in entities.values()}


def page(request: Request, name: str, user: Any = None, **data: Any) -> Response:
    """Общая навигация с учётом прав."""
    menu = (
        [
            e
            for e in entities.values()
            if allowed(user, e, "list") or allowed(user, e, "create")
        ]
        if user or not auth["enabled"]
        else []
    )
    return templates.TemplateResponse(
        request, name, dict(d=domain, menu=menu, user=user, allowed=allowed, **data)
    )


async def account(request: Request, db: AsyncSession = Depends(get_db)) -> Response:
    """Публичные формы входа и регистрации."""
    if not auth["enabled"]:
        return RedirectResponse("/")
    if request.cookies.get("access"):
        try:
            await resolve(request.cookies["access"], "access", db)
            return RedirectResponse("/")
        except HTTPException:
            pass
    if request.cookies.get("refresh"):
        from app.routers.auth import tokens

        try:
            user = await resolve(request.cookies["refresh"], "refresh", db)
            redirect = RedirectResponse("/")
            tokens(redirect, user)
            return redirect
        except HTTPException:
            pass
    return page(
        request,
        "auth" + request.url.path + ".html",
        e=entities[auth["entity"]],
        guest=True,
        row={},
    )


if auth["enabled"]:
    router.add_api_route("/login", account, methods=["GET"])
    if auth["registration"]:
        router.add_api_route("/register", account, methods=["GET"])


@router.get("/")
async def home(
    request: Request,
    db: AsyncSession = Depends(get_db),
    user: Any = Depends(get_current_user),
) -> Response:
    """Число доступных записей по сущностям."""
    counts = {}
    for n, e in entities.items():
        if allowed(user, e, "list"):
            counts[n] = (await listing(db, e, user, {}, 0, 1, "", ""))["total"]
    return page(request, "home.html", user, counts=counts)


@router.get("/ui/{table}")
@router.get("/ui/{table}/{key}")
@router.get("/ui/{table}/{key}/edit")
async def records(
    request: Request,
    table: str,
    key: str = "",
    skip: int = Query(0, ge=0),
    limit: int = Query(20, ge=1, le=200),
    q: str = "",
    sort: str = "",
    db: AsyncSession = Depends(get_db),
    user: Any = Depends(get_current_user),
) -> Response:
    """Список, карточка и редактор."""
    e = tables.get(table)
    if not e:
        raise HTTPException(404)
    if not key:
        action = "list"
    elif request.url.path.endswith("/edit"):
        action = "edit"
    elif key == "new":
        action = "create"
    else:
        action = "detail"
    if action not in e["pages"]:
        raise HTTPException(404)
    data: dict[str, Any] = dict(row={}, e=e, options={}, base="/ui/" + table)
    if not key:
        data.update(
            await listing(db, e, user, request.query_params, skip, limit, q, sort)
        )
    elif action == "create":
        authorize(user, e, "create")
    elif key.isdecimal():
        obj = await fetch(db, e, int(key))
        authorize(user, e, "detail", obj)
        if action == "edit":
            authorize(user, e, "update", obj)
        data["row"] = obj
    else:
        raise HTTPException(404)
    data["hide_owner"] = not {
        "*",
        "update" if action == "edit" else "create",
    }.intersection(permissions(user))
    for f in e["fields"]:
        if f["foreign_key"] and not f["hidden"]:
            target = tables[f["foreign_key"].split(".")[0]]
            if allowed(user, target, "list"):
                result = await listing(db, target, user, {}, 0, 1001, "", "")
                if result["total"] > 1000:
                    continue
                data["options"][f["name"]] = {
                    getattr(r, target["pk"]): getattr(r, target["display_field"])
                    for r in result["items"]
                }
    return page(request, f"{e['name']}/{action}.html", user, action=action, **data)


def install_pages(app: FastAPI) -> None:
    """Подключить HTML, статику и обработчики ошибок страниц."""
    prefix = domain["project"]["base_url"]
    app.mount("/static", StaticFiles(directory="app/static"))
    app.include_router(router)

    @app.exception_handler(StarletteHTTPException)
    async def error(request: Request, exc: StarletteHTTPException) -> Response:
        """Страницы ошибок отделены от JSON API."""
        if not request.url.path.startswith(prefix + "/"):
            if exc.status_code == 401:
                return RedirectResponse("/login")
            if exc.status_code == 404:
                return templates.TemplateResponse(
                    request, "errors/404.html", {"d": domain}, status_code=404
                )
        return JSONResponse({"detail": exc.detail}, exc.status_code)

    @app.exception_handler(Exception)
    async def server_error(request: Request, exc: Exception) -> Response:
        """Непредвиденная ошибка без внутренней трассировки."""
        if request.url.path.startswith(prefix + "/"):
            return JSONResponse({"detail": "Ошибка сервера"}, 500)
        return templates.TemplateResponse(
            request, "errors/500.html", {"d": domain}, status_code=500
        )
