from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Response, status

from app.db.auth_project_store import (
    create_project,
    delete_project,
    get_project,
    list_projects,
    update_project,
)
from app.models.auth_schemas import (
    ProjectCreateRequest,
    ProjectListResponse,
    ProjectSummary,
    ProjectUpdateRequest,
    UserPublic,
)
from app.services.auth_service import require_current_user

router = APIRouter(prefix="/api/v1/projects", tags=["Projects"])


def _not_found_exc(project_id: str) -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_404_NOT_FOUND,
        detail={
            "error": "project_not_found",
            "message": f"Project '{project_id}' was not found.",
        },
    )


@router.get(
    "",
    response_model=ProjectListResponse,
)
def list_user_projects(
    current_user: UserPublic = Depends(require_current_user),
) -> ProjectListResponse:
    """Return all saved expansion projects belonging to the authenticated user."""
    items = list_projects(current_user.id)
    return ProjectListResponse(projects=items, total=len(items))


@router.post(
    "",
    response_model=ProjectSummary,
    status_code=status.HTTP_201_CREATED,
)
def create_user_project(
    payload: ProjectCreateRequest,
    current_user: UserPublic = Depends(require_current_user),
) -> ProjectSummary:
    """Create a new expansion project workspace for the authenticated user."""
    return create_project(user_id=current_user.id, req=payload)


@router.get(
    "/{project_id}",
    response_model=ProjectSummary,
)
def get_user_project(
    project_id: str,
    current_user: UserPublic = Depends(require_current_user),
) -> ProjectSummary:
    """Retrieve one expansion project owned by the authenticated user."""
    project = get_project(project_id=project_id, user_id=current_user.id)
    if project is None:
        raise _not_found_exc(project_id)
    return project


@router.patch(
    "/{project_id}",
    response_model=ProjectSummary,
)
def update_user_project(
    project_id: str,
    payload: ProjectUpdateRequest,
    current_user: UserPublic = Depends(require_current_user),
) -> ProjectSummary:
    """Update project metadata owned by the authenticated user."""
    project = update_project(
        project_id=project_id,
        user_id=current_user.id,
        req=payload,
    )
    if project is None:
        raise _not_found_exc(project_id)
    return project


@router.delete(
    "/{project_id}",
    status_code=status.HTTP_204_NO_CONTENT,
)
def remove_user_project(
    project_id: str,
    current_user: UserPublic = Depends(require_current_user),
) -> Response:
    """Delete an expansion project owned by the authenticated user."""
    deleted = delete_project(project_id=project_id, user_id=current_user.id)
    if not deleted:
        raise _not_found_exc(project_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
