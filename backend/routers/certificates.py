"""CRUD шаблонов сертификатов.

Шаблоны личные: методист видит и меняет только свои, администратор — все.
Публичного эндпоинта рендера здесь нет: участник получает сертификат один раз
в ответе `submit`, а методист — через авторизованный эндпоинт теста.
"""
import uuid

from fastapi import APIRouter, Depends

from schemas.certificate import (
    CertificateTemplateCreate,
    CertificateTemplateDetail,
    CertificateTemplateSummary,
)
from services.certificate_service import (
    create_template,
    delete_template,
    get_owned_template,
    list_templates,
    template_to_detail,
    update_template,
)
from services.deps import get_current_user

router = APIRouter(prefix='/api/certificates', tags=['certificates'])


@router.get('', response_model=list[CertificateTemplateSummary])
async def my_certificates(current=Depends(get_current_user)):
    return await list_templates(current)


@router.post('', response_model=CertificateTemplateDetail, status_code=201)
async def create(payload: CertificateTemplateCreate, current=Depends(get_current_user)):
    return template_to_detail(await create_template(payload, current))


@router.get('/{template_id}', response_model=CertificateTemplateDetail)
async def get_certificate(template_id: uuid.UUID, current=Depends(get_current_user)):
    return template_to_detail(await get_owned_template(template_id, current))


@router.put('/{template_id}', response_model=CertificateTemplateDetail)
async def edit_certificate(
    template_id: uuid.UUID,
    payload: CertificateTemplateCreate,
    current=Depends(get_current_user),
):
    return template_to_detail(await update_template(template_id, payload, current))


@router.delete('/{template_id}', status_code=204)
async def remove_certificate(template_id: uuid.UUID, current=Depends(get_current_user)):
    await delete_template(template_id, current)
