"""The server half of the modules screen (CRX-1b, task 2734).

``GET /crm/mode`` names ``modules`` beside ``forms``, so the rail shows
"New module" to an admin only for a Native org on ``CRM_MODULES_ORGS``. The
screen fences are the vitest files ``crmModules*.test.ts``.
"""

from __future__ import annotations

import inspect


def test_the_mode_names_modules_for_a_native_org_on_the_list() -> None:
    from gateway.routes.crm import settings as crm_settings

    field = crm_settings.CrmModeModel.model_fields["modules"]
    assert field.default is None, "a CRM off the list leaves the key out"
    src = inspect.getsource(crm_settings.get_crm_mode)
    assert 'modules=True if mode == "native" and modules_allowed(org) else None' in src


def test_a_dark_mode_body_has_no_modules_key() -> None:
    from gateway.routes.crm import settings as crm_settings

    body = crm_settings.CrmModeModel(mode="native").model_dump()
    assert "modules" not in body
    assert crm_settings.CrmModeModel(mode="native", modules=True).model_dump()["modules"] is True
