"""The fictional world of the Aroh manufacturing demo: Kaveri Precision Industries.

Pure data. No I/O, no clock, no randomness. Every list is a tuple of frozen
dataclasses, built once at import from hand-written rows plus index arithmetic,
so two imports on two machines give the same world.

Every person, company, address and phone number here is invented. Every email
address uses the reserved ``.example`` domain, except the OWNER, who is a real
person and signs in with his own address on the TEST stack only. Phone numbers
use the clearly fake ``+91 98000 000NN`` range.

Slices S1..S7 join on these keys and on these email addresses (S2 mail senders
are CRM contacts in S3), so a key or an address here is an interface.
"""

from __future__ import annotations

import dataclasses
import uuid
from dataclasses import dataclass

# ── Identity of the world ────────────────────────────────────────────────

#: The fixed namespace of every id in this demo. Never change it: a rerun must
#: hit the same rows.
NAMESPACE = uuid.UUID("6b1f0a52-3c1e-5d8e-9a47-0c2a8f6e4d11")


@dataclass(frozen=True)
class Company:
    name: str
    slug: str
    domain: str
    org_id: uuid.UUID
    description: str
    city: str


COMPANY = Company(
    name="Kaveri Precision Industries",
    slug="kaveri-demo",
    domain="kaveri.example",
    org_id=uuid.uuid5(NAMESPACE, "org:kaveri-demo"),
    description=(
        "A CNC machining, fabrication and assembly plant in Hosur, with an "
        "industrial-trading arm in Bengaluru (bearings, motors, valves and MRO "
        "supplies) and a small software and IoT team that builds machine "
        "monitoring for customers."
    ),
    city="Hosur",
)
ORG_ID = COMPANY.org_id
DOMAIN = COMPANY.domain


def phone(nn: int) -> str:
    """The fake phone number ``+91 98000 000NN``, for NN in 1..99."""
    if not 1 <= nn <= 99:
        raise ValueError(f"phone slot {nn} is outside 1..99")
    return f"+91 98000 000{nn:02d}"


# ── People ───────────────────────────────────────────────────────────────

@dataclass(frozen=True)
class Department:
    key: str
    name: str
    head: str  # person key ("owner" for Leadership)


@dataclass(frozen=True)
class Person:
    key: str
    name: str
    email: str
    title: str
    dept: str
    manager: str | None  # person key; None only for the OWNER
    phone: str
    skills: tuple[str, ...]
    #: The org_role slug the foundation seed grants. The OWNER's role comes
    #: from provision_organization.
    role: str = "member"


OWNER = Person(
    key="owner",
    name="Ishaan Pilar",
    email="ishaan.pilar@dewin.in",
    title="Managing Director",
    dept="leadership",
    manager=None,
    phone=phone(1),
    skills=("Business strategy", "Manufacturing operations", "Key accounts",
            "Industrial IoT"),
    role="owner",
)

DEPARTMENTS: tuple[Department, ...] = (
    Department("leadership", "Leadership", "owner"),
    Department("sales_trading", "Sales (Trading)", "vikram"),
    Department("sales_projects", "Sales (Projects)", "kavya"),
    Department("production", "Production", "suresh"),
    Department("quality", "Quality", "lakshmi"),
    Department("procurement", "Procurement", "harish"),
    Department("stores", "Stores & Logistics", "manjunath"),
    Department("finance", "Finance", "anita"),
    Department("hr", "HR", "deepa"),
    Department("software", "Software & IoT", "arvind"),
)

# Hand-written leadership, assistants and heads.
# key, name, title, dept, manager, skills
_HEADS = (
    ("priya", "Priya Venkatesh", "Executive Assistant to the MD", "leadership", "owner",
     ("Calendar management", "Board papers", "Travel", "Vendor follow-up")),
    ("ramesh", "Ramesh Iyer", "Director, Operations", "leadership", "owner",
     ("Lean manufacturing", "Capacity planning", "OEE", "Plant P&L")),
    ("anita", "Anita Deshpande", "Chief Financial Officer", "finance", "owner",
     ("GST compliance", "Working capital", "Costing", "Audit")),
    ("vikram", "Vikram Shetty", "Head of Sales, Trading", "sales_trading", "owner",
     ("Distributor network", "Bearings", "Pricing", "Key accounts")),
    ("kavya", "Kavya Reddy", "Head of Sales, Projects", "sales_projects", "owner",
     ("Tender response", "Fabrication estimating", "Key accounts", "Negotiation")),
    ("arvind", "Arvind Subramanian", "Head of Software & IoT", "software", "owner",
     ("Python", "Edge devices", "MQTT", "Product management")),
    ("deepa", "Deepa Menon", "HR Manager", "hr", "owner",
     ("Hiring", "Payroll", "Factories Act", "Training")),
    ("suresh", "Suresh Gowda", "Production Manager", "production", "ramesh",
     ("CNC programming", "Shift planning", "Kaizen", "Fixture design")),
    ("lakshmi", "Lakshmi Narayanan", "Quality Manager", "quality", "ramesh",
     ("ISO 9001", "PPAP", "CMM inspection", "Root cause analysis")),
    ("harish", "Harish Kulkarni", "Procurement Manager", "procurement", "ramesh",
     ("Vendor development", "Negotiation", "Steel sourcing", "SAP MM")),
    ("manjunath", "Manjunath Rao", "Stores & Logistics Lead", "stores", "ramesh",
     ("Inventory control", "Dispatch", "E-way bills", "FIFO")),
    # Supervisors with their own teams below.
    ("ganesh", "Ganesh Murthy", "Shift Supervisor, CNC", "production", "suresh",
     ("VMC setup", "Fanuc", "Shift planning", "Safety")),
    ("farhan", "Farhan Qureshi", "Shift Supervisor, Fabrication", "production", "suresh",
     ("MIG welding", "Sheet metal", "Jig design", "Safety")),
)

# First names and surnames for the generated staff. Index arithmetic combines
# them, and the first names are unique, so each key is unique.
_FIRST = (
    "arjun", "meena", "rahul", "sneha", "karthik", "divya", "naveen", "pooja",
    "sanjay", "nisha", "rohit", "asha", "imran", "geetha", "prakash", "swati",
    "abdul", "revathi", "kiran", "shalini", "mohan", "bhavana", "joseph", "tanvi",
    "venkat", "ritu", "sameer", "chitra", "anil", "zoya", "dinesh", "radha",
    "gautam", "neha", "sunil", "fatima", "ajay", "uma", "nikhil", "mary",
    "pradeep", "jyothi", "vinod", "hema", "rajesh", "aisha", "tarun",
)
_LAST = (
    "Hegde", "Pillai", "Nair", "Joshi", "Bhat", "Krishnan", "Patil", "Das",
    "Fernandes", "Chandra", "Raju", "Shah", "Banerjee", "Kamath", "Sethi",
    "Khan", "Varghese", "Mishra", "Acharya", "Pandey",
)

# Generated staff: dept, manager key, how many, titles cycled, skills cycled.
_STAFF_PLAN = (
    ("production", "ganesh", 8,
     ("CNC Operator", "VMC Setter", "CNC Programmer", "Turning Centre Operator"),
     (("Fanuc", "Drawing reading", "Vernier and micrometer"),
      ("Siemens 840D", "Tool offsets", "5S"),
      ("Mastercam", "G-code", "Fixture design"))),
    ("production", "farhan", 5,
     ("Welder", "Fabricator", "Assembly Technician", "Painter"),
     (("MIG welding", "TIG welding", "Drawing reading"),
      ("Sheet metal", "Press brake", "Jig setup"),
      ("Assembly", "Torque tools", "Hydraulics"))),
    ("production", "suresh", 2,
     ("Planning Engineer", "Maintenance Engineer"),
     (("Production planning", "Excel", "MRP"),
      ("Preventive maintenance", "PLC", "Hydraulics"))),
    ("quality", "lakshmi", 4,
     ("Quality Inspector", "CMM Operator", "Quality Engineer", "Supplier Quality Engineer"),
     (("CMM inspection", "GD&T", "Gauges"),
      ("PPAP", "FMEA", "Control plans"))),
    ("procurement", "harish", 3,
     ("Purchase Executive", "Buyer, Steel and Castings", "Buyer, Traded Goods"),
     (("Vendor follow-up", "PO management", "Tally"),
      ("Negotiation", "Costing", "Vendor rating"))),
    ("stores", "manjunath", 3,
     ("Storekeeper", "Dispatch Executive", "Logistics Coordinator"),
     (("Inventory control", "Barcode scanning", "FIFO"),
      ("E-way bills", "Transport booking", "Packing"))),
    ("sales_trading", "vikram", 5,
     ("Sales Engineer, Bearings", "Sales Engineer, Motors", "Inside Sales Executive",
      "Key Account Manager", "Sales Coordinator"),
     (("Bearings", "Distributor sales", "CRM"),
      ("Motors and drives", "Quotations", "Field sales"),
      ("Order processing", "Customer follow-up", "Excel"))),
    ("sales_projects", "kavya", 4,
     ("Project Sales Engineer", "Estimation Engineer", "Proposal Engineer",
      "Key Account Manager"),
     (("Tender response", "Estimating", "AutoCAD"),
      ("Costing", "Fabrication drawings", "Client meetings"))),
    ("finance", "anita", 3,
     ("Accounts Executive", "Receivables Executive", "Cost Accountant"),
     (("Tally", "GST returns", "Invoicing"),
      ("Collections", "Bank reconciliation", "TDS"))),
    ("hr", "deepa", 2,
     ("HR Executive", "Training Coordinator"),
     (("Payroll", "Attendance", "Onboarding"),
      ("Skill matrix", "Safety training", "Induction"))),
    ("software", "arvind", 6,
     ("Embedded Engineer", "Backend Engineer", "Frontend Engineer",
      "Data Engineer", "IoT Field Engineer", "QA Engineer"),
     (("C", "ESP32", "Modbus"),
      ("Python", "PostgreSQL", "MQTT"),
      ("TypeScript", "React", "Dashboards"))),
    ("leadership", "priya", 1,
     ("Office Administrator",),
     (("Front office", "Travel desk", "Facilities"),)),
)


def _build_people() -> tuple[Person, ...]:
    out: list[Person] = []
    slot = 2  # phone slot 1 is the OWNER
    for key, name, title, dept, mgr, skills in _HEADS:
        out.append(Person(key, name, f"{key}@{DOMAIN}", title, dept, mgr,
                          phone(slot), skills))
        slot += 1
    i = 0
    for dept, mgr, count, titles, skillsets in _STAFF_PLAN:
        for j in range(count):
            first = _FIRST[i]
            last = _LAST[(i * 7) % len(_LAST)]
            out.append(Person(
                key=first,
                name=f"{first.capitalize()} {last}",
                email=f"{first}@{DOMAIN}",
                title=titles[j % len(titles)],
                dept=dept,
                manager=mgr,
                phone=phone(slot),
                skills=skillsets[j % len(skillsets)],
            ))
            slot += 1
            i += 1
    return tuple(out)


#: Every member except the OWNER. The foundation seed writes OWNER + PEOPLE.
PEOPLE: tuple[Person, ...] = _build_people()

# ── Customers and suppliers ──────────────────────────────────────────────


@dataclass(frozen=True)
class Contact:
    key: str
    name: str
    email: str
    phone: str
    title: str


@dataclass(frozen=True)
class Customer:
    key: str
    name: str
    domain: str
    city: str
    segment: str
    contacts: tuple[Contact, ...]
    hero: bool = False

    @property
    def contact(self) -> Contact:
        """The primary contact."""
        return self.contacts[0]


@dataclass(frozen=True)
class Supplier:
    key: str
    name: str
    domain: str
    city: str
    category: str
    contacts: tuple[Contact, ...]

    @property
    def contact(self) -> Contact:
        return self.contacts[0]


SEGMENTS = (
    "Automotive OEM", "Tier-1 auto supplier", "Pharma machinery", "Food processing",
    "Textile mills", "Cement", "Power and utilities", "EPC contractor",
    "Water treatment", "Agri equipment", "Railways", "Defence and aerospace",
)
CITIES = (
    "Coimbatore", "Bengaluru", "Chennai", "Pune", "Hosur", "Mysuru", "Hyderabad",
    "Ahmedabad", "Nashik", "Madurai", "Salem", "Belagavi",
)

# Contact names. Index arithmetic picks a first name and a surname.
_C_FIRST = (
    "Anand", "Bharathi", "Chetan", "Deepika", "Elango", "Farida", "Girish",
    "Hari", "Indira", "Jagdish", "Kamala", "Lokesh", "Madhavi", "Nagaraj",
    "Omkar", "Padma", "Raghav", "Sarala", "Thomas", "Usha", "Varun", "Yamini",
    "Balaji", "Shobha", "Ravi", "Lalitha", "Kishore", "Nandini", "Sudhir",
)
_C_LAST = (
    "Agarwal", "Bose", "Chari", "Dutta", "Gupta", "Iyengar", "Jain", "Kapoor",
    "Lobo", "Menon", "Naidu", "Prasad", "Rangan", "Saxena", "Thakur", "Verma",
    "Wadia", "Yadav", "Zachariah",
)
_C_TITLES = (
    "Purchase Manager", "Maintenance Head", "Plant Head", "Project Manager",
    "Stores In-charge", "Director", "Senior Buyer", "Quality Head",
)

# Contact phones. Slots 1..61 belong to members. Contacts share slots 62..99,
# so a contact phone is NOT unique. The hero contacts take the first slots,
# and those slots are unique. Join on email, never on a contact phone.
_FIRST_CONTACT_SLOT = 62


def _contact_phone(n: int) -> str:
    return phone(_FIRST_CONTACT_SLOT + n % (100 - _FIRST_CONTACT_SLOT))


def _mk_contact(key: str, first: str, last: str, domain: str, title: str,
                n: int) -> Contact:
    return Contact(
        key=key,
        name=f"{first} {last}",
        email=f"{first.lower()}.{last.lower()}@{domain}",
        phone=_contact_phone(n),
        title=title,
    )


# The four hero customers, hand-written. Each has a STORYLINE below.
_HERO_CUSTOMERS = (
    ("nilgiri", "Nilgiri Auto Components Pvt Ltd", "nilgiriauto.example",
     "Coimbatore", "Tier-1 auto supplier",
     (("Raghav", "Menon", "Purchase Manager"), ("Shobha", "Iyengar", "Quality Head"))),
    ("deccan", "Deccan Cement Works Ltd", "deccancement.example", "Belagavi",
     "Cement", (("Balaji", "Naidu", "Maintenance Head"),
                ("Madhavi", "Prasad", "Senior Buyer"),
                ("Kishore", "Rangan", "Plant Head"))),
    ("sahyadri", "Sahyadri Pharma Machines", "sahyadripharma.example", "Pune",
     "Pharma machinery", (("Nandini", "Kapoor", "Director"),)),
    ("tungabhadra", "Tungabhadra Water Systems", "tbwater.example", "Hyderabad",
     "Water treatment", (("Sudhir", "Verma", "Project Manager"),
                         ("Lalitha", "Chari", "Purchase Manager"))),
)

_CUST_PREFIX = (
    "Krishna", "Godavari", "Vindhya", "Malabar", "Konkan", "Cauvery", "Narmada",
    "Palar", "Satpura", "Shivalik", "Coromandel", "Hampi", "Vijaya", "Sindhu",
    "Bhavani", "Amrit", "Annapurna", "Garuda",
)
_CUST_SUFFIX = (
    ("Engineering Works", "engg"), ("Industries Ltd", "ind"),
    ("Forgings Pvt Ltd", "forge"), ("Agro Machines", "agro"),
    ("Power Systems", "power"), ("Textiles Ltd", "tex"),
    ("Rail Products", "rail"), ("Food Processing Co", "foods"),
)
N_CUSTOMERS = 40


def _build_customers() -> tuple[Customer, ...]:
    out: list[Customer] = []
    n = 0  # contact phone counter
    for key, name, domain, city, segment, contacts in _HERO_CUSTOMERS:
        cs = []
        for k, (first, last, title) in enumerate(contacts):
            cs.append(_mk_contact(f"{key}-{k + 1}", first, last, domain, title, n))
            n += 1
        out.append(Customer(key, name, domain, city, segment, tuple(cs), hero=True))
    i = 0
    while len(out) < N_CUSTOMERS:
        prefix = _CUST_PREFIX[i % len(_CUST_PREFIX)]
        word, short = _CUST_SUFFIX[(i * 3 + i // len(_CUST_PREFIX)) % len(_CUST_SUFFIX)]
        key = f"{prefix.lower()}-{short}"
        domain = f"{prefix.lower()}{short}.example"
        cs = []
        for k in range(1 + i % 3):
            m = i * 3 + k
            first = _C_FIRST[m % len(_C_FIRST)]
            last = _C_LAST[(m * 5 + k) % len(_C_LAST)]
            title = _C_TITLES[(i + k) % len(_C_TITLES)]
            cs.append(_mk_contact(f"{key}-{k + 1}", first, last, domain, title, n))
            n += 1
        out.append(Customer(
            key=key,
            name=f"{prefix} {word}",
            domain=domain,
            city=CITIES[i % len(CITIES)],
            segment=SEGMENTS[(i * 5) % len(SEGMENTS)],
            contacts=tuple(cs),
        ))
        i += 1
    return tuple(out)


CUSTOMERS: tuple[Customer, ...] = _build_customers()

SUPPLIER_CATEGORIES = (
    "Steel bar stock", "Castings", "Bearings (OEM distributor)", "Motors (OEM)",
    "Valves (OEM)", "Fasteners", "Cutting tools and inserts", "Paint and coatings",
    "Freight and logistics", "Packaging", "Electronics and sensors",
    "Heat treatment", "Sheet metal", "Hydraulics", "MRO consumables",
)
_SUP_NAMES = (
    ("jsr-steel", "JSR Steel Traders", "Chennai"),
    ("anvil-castings", "Anvil Castings Pvt Ltd", "Coimbatore"),
    ("orbit-bearings", "Orbit Bearing Distributors", "Bengaluru"),
    ("dynamo-motors", "Dynamo Motors India", "Ahmedabad"),
    ("flowline-valves", "Flowline Valves Ltd", "Vadodara"),
    ("ironbolt", "Ironbolt Fasteners", "Ludhiana"),
    ("sharp-edge", "Sharp Edge Tooling", "Bengaluru"),
    ("colourcoat", "Colourcoat Paints", "Hosur"),
    ("swift-cargo", "Swift Cargo Movers", "Hosur"),
    ("boxwell", "Boxwell Packaging", "Krishnagiri"),
    ("sensorika", "Sensorika Electronics", "Bengaluru"),
    ("thermotreat", "Thermotreat Heat Treaters", "Hosur"),
    ("plateline", "Plateline Sheet Metals", "Chennai"),
    ("hydropower-sys", "Hydropower Hydraulic Systems", "Pune"),
    ("mro-mart", "MRO Mart Supplies", "Bengaluru"),
)


def _build_suppliers() -> tuple[Supplier, ...]:
    out = []
    n = 200  # a different phone counter offset from customers
    for i, (key, name, city) in enumerate(_SUP_NAMES):
        domain = f"{key.replace('-', '')}.example"
        m = 100 + i * 2
        first = _C_FIRST[m % len(_C_FIRST)]
        last = _C_LAST[(m * 3) % len(_C_LAST)]
        c = _mk_contact(f"{key}-1", first, last, domain, "Sales Manager", n + i)
        out.append(Supplier(key, name, domain, city, SUPPLIER_CATEGORIES[i], (c,)))
    return tuple(out)


SUPPLIERS: tuple[Supplier, ...] = _build_suppliers()

# ── Products ─────────────────────────────────────────────────────────────


@dataclass(frozen=True)
class Product:
    sku: str
    name: str
    category: str
    unit: str
    price_inr: int  # list price for one unit


PRODUCT_CATEGORIES = (
    "machined part", "fabricated assembly", "traded bearing", "motor", "valve", "MRO",
)

PRODUCTS: tuple[Product, ...] = tuple(Product(*row) for row in (
    ("KPI-MP-101", "Gearbox housing, machined (EN-GJL-250)", "machined part", "pc", 4_850),
    ("KPI-MP-102", "Pump shaft, EN8, ground", "machined part", "pc", 1_920),
    ("KPI-MP-103", "Flange adaptor, SS304", "machined part", "pc", 2_640),
    ("KPI-MP-104", "Hydraulic manifold block", "machined part", "pc", 12_400),
    ("KPI-MP-105", "Brake caliper bracket", "machined part", "pc", 685),
    ("KPI-MP-106", "Spindle nose, hardened", "machined part", "pc", 9_300),
    ("KPI-FA-201", "Conveyor drive frame", "fabricated assembly", "set", 86_000),
    ("KPI-FA-202", "Kiln inlet seal assembly", "fabricated assembly", "set", 3_45_000),
    ("KPI-FA-203", "Skid for dosing pump", "fabricated assembly", "set", 1_18_000),
    ("KPI-FA-204", "Machine guard enclosure", "fabricated assembly", "set", 42_500),
    ("KPI-FA-205", "Filter press frame", "fabricated assembly", "set", 2_65_000),
    ("TRD-BR-301", "Deep groove ball bearing 6205-2RS", "traded bearing", "pc", 210),
    ("TRD-BR-302", "Spherical roller bearing 22220 E", "traded bearing", "pc", 14_800),
    ("TRD-BR-303", "Taper roller bearing 32210", "traded bearing", "pc", 1_650),
    ("TRD-BR-304", "Plummer block SNL 516", "traded bearing", "pc", 6_900),
    ("TRD-BR-305", "Cylindrical roller bearing NU 2214", "traded bearing", "pc", 5_400),
    ("TRD-BR-306", "Angular contact bearing 7310 BEP", "traded bearing", "pc", 4_300),
    ("TRD-MO-401", "IE3 motor 7.5 kW 4-pole foot mount", "motor", "pc", 38_500),
    ("TRD-MO-402", "IE3 motor 22 kW 4-pole", "motor", "pc", 1_02_000),
    ("TRD-MO-403", "Geared motor 2.2 kW helical", "motor", "pc", 46_000),
    ("TRD-MO-404", "Flameproof motor 11 kW", "motor", "pc", 1_38_000),
    ("TRD-MO-405", "VFD 15 kW", "motor", "pc", 72_000),
    ("TRD-VL-501", "Butterfly valve DN150 PN16", "valve", "pc", 11_200),
    ("TRD-VL-502", "Ball valve 2 in SS316 flanged", "valve", "pc", 8_750),
    ("TRD-VL-503", "Gate valve DN100 cast steel", "valve", "pc", 16_400),
    ("TRD-VL-504", "Pneumatic actuator with solenoid", "valve", "pc", 21_500),
    ("TRD-VL-505", "Non-return valve DN80", "valve", "pc", 6_300),
    ("TRD-MR-601", "Lithium grease EP2, 18 kg", "MRO", "bucket", 4_200),
    ("TRD-MR-602", "V-belt B-68 (set of 4)", "MRO", "set", 1_480),
    ("TRD-MR-603", "Safety gloves, cut-resistant (pack of 12)", "MRO", "pack", 1_150),
    ("TRD-MR-604", "Carbide insert CNMG 120408 (box of 10)", "MRO", "box", 3_600),
))

# ── CRM: stages and deals ────────────────────────────────────────────────


@dataclass(frozen=True)
class Stage:
    name: str
    probability: int  # per cent
    kind: str  # "open", "won" or "lost"


STAGES: tuple[Stage, ...] = (
    Stage("Enquiry", 10, "open"),
    Stage("Qualified", 20, "open"),
    Stage("Technical review", 35, "open"),
    Stage("Quotation sent", 50, "open"),
    Stage("Negotiation", 70, "open"),
    Stage("PO awaited", 90, "open"),
    Stage("Won", 100, "won"),
    Stage("Lost", 0, "lost"),
)


@dataclass(frozen=True)
class Deal:
    key: str
    title: str
    customer: str  # customer key
    contact: str  # contact key of that customer
    products: tuple[str, ...]  # SKUs
    value_inr: int
    stage: str  # a STAGES name
    owner: str  # person key
    close_offset: int  # days from the anchor Monday; negative is past


_HERO_DEALS = (
    Deal("DL-2041", "Nilgiri: 4,000 brake caliper brackets per month",
         "nilgiri", "nilgiri-1", ("KPI-MP-105",), 32_88_000, "Negotiation",
         "kavya", 9),
    Deal("DL-2042", "Deccan: kiln inlet seal and bearings shutdown kit",
         "deccan", "deccan-1", ("KPI-FA-202", "TRD-BR-302", "TRD-BR-304"),
         5_18_400, "Quotation sent", "vikram", 14),
    Deal("DL-2043", "Sahyadri: IoT spindle monitoring pilot, 12 machines",
         "sahyadri", "sahyadri-1", ("KPI-MP-106",), 7_80_000, "Technical review",
         "arvind", 30),
    Deal("DL-2044", "Tungabhadra: filter press frames and valves",
         "tungabhadra", "tungabhadra-1", ("KPI-FA-205", "TRD-VL-501", "TRD-VL-504"),
         13_92_000, "PO awaited", "kavya", 4),
)

#: The member keys who own deals, by arm of the business.
_TRADING_OWNERS = ("vikram", *(
    p.key for p in PEOPLE if p.dept == "sales_trading"))
_PROJECT_OWNERS = ("kavya", *(
    p.key for p in PEOPLE if p.dept == "sales_projects"))
N_DEALS = 120


def _build_deals() -> tuple[Deal, ...]:
    out = list(_HERO_DEALS)
    plain = [c for c in CUSTOMERS if not c.hero]
    i = 0
    while len(out) < N_DEALS:
        key = f"DL-{2041 + len(out)}"
        cust = plain[(i * 7) % len(plain)]
        contact = cust.contacts[i % len(cust.contacts)]
        nprod = 1 + i % 3
        skus = tuple(PRODUCTS[(i * 11 + k * 5) % len(PRODUCTS)].sku for k in range(nprod))
        skus = tuple(dict.fromkeys(skus))  # keep order, drop a repeat
        value = 0
        for k, sku in enumerate(skus):
            price = product(sku).price_inr
            qty = 2 + ((i + k) * 13) % 40
            if price < 5_000:
                qty *= 25
            value += price * qty
        stage = STAGES[i % len(STAGES)]
        # An open deal closes -5 .. +90 days out. A closed one closed in the past.
        close = (-5 + (i * 17) % 96 if stage.kind == "open"
                 else -3 - (i * 13) % 120)
        traded = all(sku.startswith("TRD-") for sku in skus)
        owners = _TRADING_OWNERS if traded else _PROJECT_OWNERS
        first = product(skus[0])
        out.append(Deal(
            key=key,
            title=f"{cust.name.split()[0]}: {first.name}",
            customer=cust.key,
            contact=contact.key,
            products=skus,
            value_inr=value,
            stage=stage.name,
            owner=owners[i % len(owners)],
            close_offset=close,
        ))
        i += 1
    return tuple(out)


# ── Projects ─────────────────────────────────────────────────────────────

SPACES: tuple[str, ...] = ("Plant Ops", "Customer Projects", "Trading Desk")


@dataclass(frozen=True)
class Project:
    key: str
    name: str
    space: str  # a SPACES name
    lead: str  # person key
    members: tuple[str, ...]  # person keys, the lead included
    customer: str | None  # customer key, for a customer project
    description: str


PROJECTS: tuple[Project, ...] = (
    Project("pj-vmc-commission", "Commission the new 5-axis VMC", "Plant Ops", "suresh",
            ("suresh", "ganesh", "arjun", "karthik", "lakshmi"), None,
            "Install, level, run trials and sign off the new 5-axis VMC by month end."),
    Project("pj-iso-audit", "ISO 9001 surveillance audit", "Plant Ops", "lakshmi",
            ("lakshmi", "ramesh", "deepa", "harish", "manjunath"), None,
            "Close last year's findings and prepare every department for the audit."),
    Project("pj-nilgiri-ppap", "Nilgiri caliper bracket PPAP", "Customer Projects",
            "kavya", ("kavya", "lakshmi", "suresh", "ganesh"), "nilgiri",
            "Sample run, PPAP file and capacity proof for 4,000 brackets a month."),
    Project("pj-deccan-shutdown", "Deccan kiln shutdown kit", "Customer Projects",
            "vikram", ("vikram", "farhan", "harish", "manjunath"), "deccan",
            "Fabricate the inlet seal and stage bearings before the January shutdown."),
    Project("pj-sahyadri-iot", "Sahyadri spindle monitoring pilot", "Customer Projects",
            "arvind", ("arvind", "mary", "pradeep", "jyothi", "kavya"), "sahyadri",
            "Fit 12 spindles with vibration sensors and a live dashboard."),
    Project("pj-trading-q4", "Trading desk Q4 push", "Trading Desk", "vikram",
            ("vikram", "ritu", "sameer", "chitra", "anil"), None,
            "Hit the bearings and motors target for the quarter, and clear aged stock."),
)

# ── Storylines ───────────────────────────────────────────────────────────


@dataclass(frozen=True)
class ApprovalTarget:
    kind: str  # "purchase_order", "discount", "leave", "credit_limit"
    ref: str
    summary: str
    amount_inr: int | None
    requested_by: str  # person key


@dataclass(frozen=True)
class Storyline:
    key: str
    customer: str  # customer key
    deal: str  # deal key
    threads: tuple[str, ...]  # thread keys the email slice uses
    task_titles: tuple[str, ...]
    approvals: tuple[ApprovalTarget, ...]
    summary: str


STORYLINES: tuple[Storyline, ...] = (
    Storyline(
        key="nilgiri-ramp",
        customer="nilgiri",
        deal="DL-2041",
        threads=("nilgiri-rfq-brackets", "nilgiri-ppap-samples", "nilgiri-price-push"),
        task_titles=(
            "Run 50-piece sample batch of caliper brackets",
            "Send PPAP level 3 file to Nilgiri quality",
            "Answer Nilgiri's 6% price-down request",
        ),
        approvals=(
            ApprovalTarget("discount", "DL-2041", "3% volume discount for Nilgiri",
                           98_640, "kavya"),
        ),
        summary=("Nilgiri wants 4,000 brackets a month and pushes for 6% off. "
                 "The PPAP samples are due before they sign."),
    ),
    Storyline(
        key="deccan-shutdown",
        customer="deccan",
        deal="DL-2042",
        threads=("deccan-shutdown-enquiry", "deccan-bearing-delivery",
                 "deccan-drawing-revision"),
        task_titles=(
            "Confirm bearing stock for the Deccan shutdown kit",
            "Revise the kiln seal drawing to rev C",
            "Book the truck for the Belagavi dispatch",
        ),
        approvals=(
            ApprovalTarget("purchase_order", "PO-7731",
                           "Spherical roller bearings from Orbit for Deccan",
                           2_96_000, "harish"),
        ),
        summary=("Deccan's kiln shutdown is fixed for January. The seal frame "
                 "and the bearings must land on site a week before."),
    ),
    Storyline(
        key="sahyadri-iot",
        customer="sahyadri",
        deal="DL-2043",
        threads=("sahyadri-pilot-scope", "sahyadri-sensor-data"),
        task_titles=(
            "Fit vibration sensors on two pilot spindles",
            "Share the first week of spindle data with Sahyadri",
        ),
        approvals=(
            ApprovalTarget("purchase_order", "PO-7735", "40 vibration sensors from Sensorika",
                           1_84_000, "arvind"),
        ),
        summary=("Sahyadri tries our spindle monitoring on 12 machines. A good "
                 "pilot opens their other two plants."),
    ),
    Storyline(
        key="tungabhadra-po",
        customer="tungabhadra",
        deal="DL-2044",
        threads=("tungabhadra-tender", "tungabhadra-po-followup",
                 "tungabhadra-credit-terms"),
        task_titles=(
            "Chase the Tungabhadra PO",
            "Agree 60-day credit terms with Tungabhadra finance",
            "Plan filter press frame fabrication slots",
        ),
        approvals=(
            ApprovalTarget("credit_limit", "tungabhadra",
                           "Raise Tungabhadra credit limit to 15 lakh",
                           15_00_000, "anita"),
            ApprovalTarget("leave", "LV-0412", "Farhan: 3 days leave next week",
                           None, "farhan"),
        ),
        summary=("Tungabhadra won the municipal tender and will send the PO this "
                 "week, if we accept 60-day credit."),
    ),
)

# ── Lookups ──────────────────────────────────────────────────────────────

_PEOPLE_BY_KEY = {p.key: p for p in (OWNER, *PEOPLE)}
_CUSTOMERS_BY_KEY = {c.key: c for c in CUSTOMERS}
_SUPPLIERS_BY_KEY = {s.key: s for s in SUPPLIERS}
_PRODUCTS_BY_SKU = {p.sku: p for p in PRODUCTS}
_DEPTS_BY_KEY = {d.key: d for d in DEPARTMENTS}
_PROJECTS_BY_KEY = {p.key: p for p in PROJECTS}
_STORIES_BY_KEY = {s.key: s for s in STORYLINES}
_STAGES_BY_NAME = {s.name: s for s in STAGES}


def person(key: str) -> Person:
    """A member by key. ``"owner"`` is the OWNER."""
    return _PEOPLE_BY_KEY[key]


def use_owner_email(email: str) -> Person:
    """Give the OWNER another address, for the production path only (S11).

    ``run.run`` calls it once, after the guard, with ``AROH_DEMO_OWNER_EMAIL``.
    Only the address changes: the key, the name and the role stay. Every
    reader takes ``world.OWNER`` at call time, so the seed then acts as it.
    """
    global OWNER
    OWNER = dataclasses.replace(OWNER, email=email)
    _PEOPLE_BY_KEY["owner"] = OWNER
    return OWNER


def customer(key: str) -> Customer:
    return _CUSTOMERS_BY_KEY[key]


def supplier(key: str) -> Supplier:
    return _SUPPLIERS_BY_KEY[key]


def product(sku: str) -> Product:
    return _PRODUCTS_BY_SKU[sku]


def department(key: str) -> Department:
    return _DEPTS_BY_KEY[key]


def project(key: str) -> Project:
    return _PROJECTS_BY_KEY[key]


def storyline(key: str) -> Storyline:
    return _STORIES_BY_KEY[key]


def stage(name: str) -> Stage:
    return _STAGES_BY_NAME[name]


DEALS: tuple[Deal, ...] = _build_deals()
_DEALS_BY_KEY = {d.key: d for d in DEALS}


def deal(key: str) -> Deal:
    return _DEALS_BY_KEY[key]


def all_contacts() -> tuple[Contact, ...]:
    """Every customer and supplier contact, customers first."""
    return tuple(c for org in (*CUSTOMERS, *SUPPLIERS) for c in org.contacts)


_CONTACTS_BY_KEY = {c.key: c for c in all_contacts()}


def contact(key: str) -> Contact:
    return _CONTACTS_BY_KEY[key]


def all_emails() -> tuple[str, ...]:
    """Every address in the world: OWNER, PEOPLE, then the contacts."""
    return (OWNER.email, *(p.email for p in PEOPLE),
            *(c.email for c in all_contacts()))


def by_email(email: str) -> Person | Contact | None:
    """The member or contact with this address, or None."""
    e = email.lower()
    for p in (OWNER, *PEOPLE):
        if p.email.lower() == e:
            return p
    for c in all_contacts():
        if c.email.lower() == e:
            return c
    return None


def org_of_contact(key: str) -> Customer | Supplier:
    """The customer or supplier that a contact belongs to."""
    for org in (*CUSTOMERS, *SUPPLIERS):
        if any(c.key == key for c in org.contacts):
            return org
    raise KeyError(key)
