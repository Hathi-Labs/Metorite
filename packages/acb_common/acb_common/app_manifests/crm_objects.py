"""The Studio objects of the system package ``crm`` (WS-OPS OPM-1b, task 4609).

Spec: ``project-docs/specs/operations_apps.md`` §5.1 and §17 (OPS-Q4), and
``building_blocks.md`` D205.5 and D205.7. A CRM object is a Studio object of
the system package ``crm``. The catalog product is the first one.

**Why a module and not ``shell/crm.json``.** The loader of the shell files
(``shell_manifest.py``) takes four envelope keys only, and ``objects`` is not
one of them. So the shell file keeps the jobs, the nav and the anchors, and
this module holds the objects of the same package. :data:`MANIFEST` is a
manifest of ``kind: system`` with the id ``crm``, and
``acb_common.studio_manifest.validate_manifest`` takes it.

**The one store.** ``gateway/studio/packages_store.ensure_system_package``
reads :data:`MANIFEST`. It keeps one ``apps`` row of the package for each
org, as the anchor of the objects, and it brings the objects to this list
through ``objects_store.sync_objects``. No other path writes them.
An org may add objects of its own beside them (CRX-1a, task 2734,
``packages_store.add_org_object``). Their names start with ``m_``, so ⚠️ no
object of this list starts with ``m_`` (``test_crm_own_modules.py``).

**One owner of ``product``.** No other manifest of the repo declares an
object named ``product``. Fence: ``tests/unit/test_crm_product_owner.py``.

**The price** (CRX 10f-1, task 6199, ``crm_complete.md`` 10f). One price of one
product in one currency, from one day. It has no cost field and no ``access``
list, so each member who passes the CRM gates reads it, as a product. The cost
is 10f-2, after C8b. ``routes/crm/prices.py`` holds the rule that a started
price is never written.

Pure data, as each module of this folder: the standard library only.
"""

from __future__ import annotations

import re

#: The id of the system package. ``apps.owner_email`` and ``apps.slug`` of its
#: anchor row are ``system:crm`` (``packages_store.system_owner``).
PACKAGE = "crm"

#: The name of the catalog product object.
PRODUCT = "product"

#: The code system of the HSN or SAC code of a product (a ``coded`` field).
HSN_SAC_SYSTEM = "in-gst-hsn-sac"

#: An HSN or SAC code is 4, 6 or 8 digits. The route refuses each other value.
HSN_SAC_RE = re.compile(r"[0-9]{4}(?:[0-9]{2}){0,2}", re.ASCII)

#: The GST rates in percent, as the options of a select field.
#: Verify on gst.gov.in. The GST Council changes the slabs. A change of this
#: list is a change of the field options, and ``sync_objects`` refuses a
#: changed option list on a stored object (``field_changed``).
GST_RATES: tuple[str, ...] = (
    "0", "0.1", "0.25", "1.5", "3", "5", "12", "18", "28", "40",
)
#: The words of a refused rate and code. The routes and the chat tool say the same ones.
GST_RATE_TEXT = "A GST rate is one of " + ", ".join(GST_RATES) + "."
HSN_SAC_TEXT = "An HSN or SAC code is 4, 6 or 8 digits."

#: The unit quantity codes (UQC) of GST, as the options of a select field.
#: Verify on gst.gov.in. The list is the UQC table of the GST returns.
UQC_CODES: tuple[str, ...] = (
    "BAG", "BAL", "BDL", "BKL", "BOU", "BOX", "BTL", "BUN", "CAN", "CBM",
    "CCM", "CMS", "CTN", "DOZ", "DRM", "GGK", "GMS", "GRS", "GYD", "KGS",
    "KLR", "KME", "LTR", "MLT", "MTR", "MTS", "NOS", "OTH", "PAC", "PCS",
    "PRS", "QTL", "ROL", "SET", "SQF", "SQM", "SQY", "TBS", "TGM", "THD",
    "TON", "TUB", "UGS", "UNT", "YDS",
)

#: The catalog product (§5.1). It holds no price: the price list is a later
#: slice (D205.7). ``sku`` is the one hot field, and the rule ``one_sku``
#: keeps it unique in the org.
PRODUCT_OBJECT: dict = {
    "name": PRODUCT,
    "label": "Product",
    "fields": [
        {"key": "sku", "type": "text", "label": "SKU", "required": True, "hot": True},
        {"key": "name", "type": "text", "label": "Name", "required": True},
        {"key": "hsn_sac", "type": "coded", "label": "HSN or SAC code",
         "system": HSN_SAC_SYSTEM},
        {"key": "gst_rate", "type": "select", "label": "GST rate (%)",
         "options": list(GST_RATES)},
        {"key": "unit", "type": "select", "label": "Unit (UQC)", "options": list(UQC_CODES)},
    ],
    "rules": [{"name": "one_sku", "kind": "unique", "fields": ["sku"]}],
}

#: The name of the price object (CRX 10f-1).
PRICE = "price"

#: The currencies of a price (FO-30, ``front_office_apps.md`` §2.1a). Each one
#: has two minor digits. ⚠️ Pinned, as :data:`GST_RATES`: ``sync_objects``
#: refuses a changed option list on a stored object (``field_changed``).
PRICE_CURRENCIES: tuple[str, ...] = ("INR", "USD", "EUR", "GBP", "AED")

#: The minor units of one unit of each currency of :data:`PRICE_CURRENCIES`.
MINOR_DIGITS = 2

#: The price of a product (CRX 10f-1). ``amount`` is a money value, and its
#: currency is the one of ``currency``. ``slot`` is the product, the currency
#: and the start day in one text, which the route writes. The rule
#: ``one_start`` keeps one price of a product, a currency and a day.
PRICE_OBJECT: dict = {
    "name": PRICE,
    "label": "Price",
    "fields": [
        {"key": "product", "type": "relation", "label": "Product", "to": PRODUCT,
         "required": True, "hot": True},
        {"key": "amount", "type": "money", "label": "Price", "required": True},
        {"key": "currency", "type": "select", "label": "Currency", "required": True,
         "options": list(PRICE_CURRENCIES)},
        {"key": "valid_from", "type": "date", "label": "Starts", "required": True, "hot": True},
        {"key": "valid_to", "type": "date", "label": "Ends"},
        {"key": "slot", "type": "text", "label": "Product, currency and start day",
         "required": True, "hot": True},
    ],
    "rules": [{"name": "one_start", "kind": "unique", "fields": ["slot"]}],
}

#: The names of the price list objects (CRX 10k-1, task 7581).
PRICE_LIST = "price_list"
PRICE_RULE = "price_rule"

#: A price list of a company, such as "Dealers". ``fold`` is the name in one
#: form, which the route writes, so two names that differ by case or spaces
#: clash in the rule ``one_name``. ``archived`` belongs to 10k-2. It is here
#: now, because a later field would stop a gateway of an older release.
PRICE_LIST_OBJECT: dict = {
    "name": PRICE_LIST,
    "label": "Price list",
    "fields": [
        {"key": "name", "type": "text", "label": "Name", "required": True},
        {"key": "fold", "type": "text", "label": "Name in one form", "required": True,
         "hot": True},
        {"key": "archived", "type": "checkbox", "label": "Archived"},
    ],
    "rules": [{"name": "one_name", "kind": "unique", "fields": ["fold"]}],
}

#: One price of one product in one list, from one quantity and one day.
#: ``min_qty`` is a whole number of thousandths, and 0 is each quantity.
#: ``slot`` is the list, the product, the currency, the quantity and the start
#: day in one text. The rule ``one_step`` keeps one price of the five.
PRICE_RULE_OBJECT: dict = {
    "name": PRICE_RULE,
    "label": "Price of a list",
    "fields": [
        {"key": "price_list", "type": "relation", "label": "Price list", "to": PRICE_LIST,
         "required": True, "hot": True},
        {"key": "product", "type": "relation", "label": "Product", "to": PRODUCT,
         "required": True, "hot": True},
        {"key": "amount", "type": "money", "label": "Price", "required": True},
        {"key": "currency", "type": "select", "label": "Currency", "required": True,
         "options": list(PRICE_CURRENCIES)},
        {"key": "min_qty", "type": "number", "label": "From quantity, in thousandths",
         "required": True},
        {"key": "valid_from", "type": "date", "label": "Starts", "required": True, "hot": True},
        {"key": "valid_to", "type": "date", "label": "Ends"},
        {"key": "slot", "type": "text",
         "label": "List, product, currency, quantity and start day",
         "required": True, "hot": True},
    ],
    "rules": [{"name": "one_step", "kind": "unique", "fields": ["slot"]}],
}

#: The objects of this package that an app of a member may name in a relation,
#: as ``crm.product`` (``studio_fields.SYSTEM_OBJECT_TARGETS``). A price is not
#: one: an app names the product, and the CRM reads its price. So the price adds
#: nothing to the target lists of the Studio, and those stay as before 10f-1.
LINK_TARGETS: tuple[str, ...] = (PRODUCT,)

#: The objects of this package that join an org only when a route asks for
#: them and the hot budget holds them (CRX 10f-1). The price is dark behind
#: ``CRM_PRICES_ORGS``: only the prices routes ask for it, so no org off the
#: flag gets it. It must never refuse the product or a module of an org near
#: the cap of 96 hot fields. ``packages_store._sync_system`` leaves it out
#: until both hold, and the prices routes then answer 409 ``catalog_no_room``.
#: The two objects of the price lists (CRX 10k-1) wait in the same way. Only the
#: routes of the price lists ask for them, behind ``CRM_PRICE_LISTS_ORGS``.
WAIT_FOR_ROOM: tuple[str, ...] = (PRICE, PRICE_LIST, PRICE_RULE)

#: The manifest of the Studio objects of the system package ``crm``.
MANIFEST: dict = {
    "studio": 1,
    "kind": "system",
    "id": PACKAGE,
    "objects": [PRODUCT_OBJECT, PRICE_OBJECT, PRICE_LIST_OBJECT, PRICE_RULE_OBJECT],
}


def price_slot(product_id: str, currency: str, valid_from: str) -> str:
    """The ``slot`` of a price: one text for the product, the currency and the
    start day, so the rule ``one_start`` keeps one price of the three."""
    return f"{product_id}|{currency}|{valid_from}"


def rule_slot(list_id: str, product_id: str, currency: str, min_qty: int,
              valid_from: str) -> str:
    """The ``slot`` of a price rule. The quantity has a fixed width, so a sort on
    the slot puts the rules of one product together, the smallest quantity first."""
    return f"{list_id}|{product_id}|{currency}|{min_qty:015d}|{valid_from}"


def hsn_sac_ok(code: object) -> bool:
    """True when *code* is an HSN or SAC code of 4, 6 or 8 digits."""
    return isinstance(code, str) and HSN_SAC_RE.fullmatch(code) is not None
