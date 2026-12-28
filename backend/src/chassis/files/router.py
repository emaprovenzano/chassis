"""Files API: confined tree, git repo status and file content."""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from typing import Annotated, Any, cast

from fastapi import APIRouter, Depends, HTTPException
from fastapi.requests import HTTPConnection
from pydantic import BaseModel

from .service import FileError, Files

router = APIRouter()


def project_files(conn: HTTPConnection) -> Files:
    return cast(Files, conn.app.state.files)


ProjectFiles = Annotated[Files, Depends(project_files)]


class WriteRequest(BaseModel):
    path: str
    text: str
    base_sha256: str


@contextmanager
def file_errors() -> Iterator[None]:
    try:
        yield
    except FileError as exc:
        raise HTTPException(status_code=exc.status, detail=exc.detail) from None


@router.get("/api/files/tree")
def tree(files: ProjectFiles, path: str = "") -> dict[str, Any]:
    with file_errors():
        return files.tree(path)


@router.get("/api/files/paths")
def paths(files: ProjectFiles) -> dict[str, Any]:
    return files.paths()


@router.get("/api/files/repos")
def repos(files: ProjectFiles) -> list[dict[str, Any]]:
    return files.repos()


@router.get("/api/files/content")
def content(path: str, files: ProjectFiles) -> dict[str, Any]:
    with file_errors():
        return files.content(path)


@router.put("/api/files/content")
def write_content(body: WriteRequest, files: ProjectFiles) -> dict[str, Any]:
    with file_errors():
        return files.write_content(body.path, body.text, body.base_sha256)


@router.get("/api/files/branches")
def branches(repo: str, files: ProjectFiles) -> dict[str, Any]:
    with file_errors():
        return files.branches(repo)


@router.get("/api/files/diff")
def diff(repo: str, files: ProjectFiles, base: str = "", head: str = "") -> dict[str, Any]:
    with file_errors():
        return files.diff(repo, base, head)
