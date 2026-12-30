"""Generate the original synthetic industrial corpus and labeled questions."""

import json
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent
COUNTS = {
    "direct": 40,
    "multi_document": 30,
    "numerical": 20,
    "insufficient": 25,
    "swedish": 25,
    "version_conflict": 15,
    "permission": 15,
}

# Held-out equipment families have no examples in the development questions.
FLEET = [
    ("M-204", "Conveyor Transfer Module", "North Bay", "cedar", 45, 18, "CF-12"),
    ("M-217", "Optical Sorting Module", "Quartz Bay", "silver", 36, 15, "OF-27"),
    ("M-231", "Case Labeling Module", "Atlas Bay", "maple", 50, 20, "LF-09"),
    ("M-246", "Carton Buffer Module", "Birch Bay", "ochre", 42, 16, "BF-43"),
    ("M-263", "Tray Indexing Module", "Orion Bay", "amber", 30, 12, "TF-38"),
    ("M-278", "Package Counting Module", "Pine Bay", "indigo", 33, 14, "PF-71"),
    ("M-290", "Barcode Inspection Module", "River Bay", "cobalt", 40, 17, "RF-04"),
    ("M-309", "Pallet Staging Module", "Summit Bay", "violet", 54, 22, "SF-46"),
    ("M-322", "Seal Inspection Module", "Grove Bay", "coral", 48, 19, "GF-52"),
    ("M-347", "Container Routing Module", "Harbor Bay", "ivory", 63, 24, "HF-85"),
]
HELDOUT = {"M-246", "M-309", "M-347"}
ISSUE_CODES = ["T07", "A11", "L03", "B19", "I06", "C15", "R21", "P18", "S09", "H27"]
OWNER_NAMES = [
    "Transfer Desk",
    "Optical Desk",
    "Label Control",
    "Buffer Desk",
    "Tray Desk",
    "Count Control",
    "Scan Desk",
    "Staging Desk",
    "Seal Desk",
    "Routing Desk",
]
SERVICE_ACTIONS = [
    "replaced the intake cartridge",
    "recorded a clean lens inspection",
    "replaced the label feed pad",
    "updated the service tracking label",
    "recorded a successfully completed tray count",
    "replaced the sensor shroud",
    "replaced the barcode scanner cover",
    "updated the visual alignment markers",
    "replaced the sample holder",
    "replaced the route label strip",
]


def ref(title, page, version="2.0"):
    return {"title": title, "version": version, "page": page}


def make_data():
    equipment = []
    documents = []
    questions = []

    for index, (code, name, bay, color, interval, reduced, part) in enumerate(FLEET):
        manual = f"{name} Service Manual"
        shift = f"{name} Shift Handbook"
        private = f"{name} Internal Review Memo"
        bulletin = f"{name} Records Bulletin"
        issue = ISSUE_CODES[index]
        owner = OWNER_NAMES[index]
        action = SERVICE_ACTIONS[index]
        day = f"2026-03-{index + 7:02}"
        sv_day = str(index + 7)
        carton = index + 4
        threshold = index + 3
        historical = interval + 25
        ticket = f"SYN-RVW-{5481 + 119 * index}"
        equipment.append(
            {
                "code": code,
                "name": name,
                "description": f"Synthetic documentation fixture for the {bay} transfer area.",
                "maintenance": [
                    {"serviced_on": day, "description": f"Routine inspection. Technician {action}."}
                ],
            }
        )

        def document(title, pages, *, version="2.0", visibility="workspace", current=True, asset_code=code):
            documents.append(
                {
                    "title": title,
                    "version": version,
                    "visibility": visibility,
                    "current": current,
                    "equipment_code": asset_code,
                    "pages": pages,
                }
            )

        document(
            manual,
            [
                (
                    f"Service schedule | {code}\n\n"
                    f"{code} has a standard filter inspection interval of {interval} days. "
                    f"The reduced filter inspection interval for {code} during dusty shifts is {reduced} days. "
                    f"The maintenance recommendation for {code} is to inspect the intake filter and record its condition in the shift ledger. "
                    f"The intake filter cartridge for {code} is part {part}."
                ),
                (
                    f"Troubleshooting and tracking | {code}\n\n"
                    f"For {code}, status banner {issue} means the inspection log has not been acknowledged. "
                    f"The equipment marker used to identify {code} on the shift board is {color}. "
                    f"The service manual for {code} is currently revision 2.0."
                ),
                (
                    f"Dokumentation för {code}\n\n"
                    f"Standardintervallet för filterkontroll på {code} är {interval} dagar. "
                    f"Under dammiga skift är intervallet för filterkontroll på {code} {reduced} dagar. "
                    f"Artikelnumret för filterkassetten på {code} är {part}. "
                    f"Felmeddelandet {issue} för {code} betyder att kontrolljournalen inte är kvitterad."
                ),
            ],
        )
        observed_maintenance = (
            f"At the last recorded service on {day}, the technician {action}. "
            f"Senaste registrerade service för {code} var den {sv_day} mars 2026."
        )
        document(
            shift,
            [
                (
                    f"Shift records | {code}\n\n"
                    f"The service ledger for {code} is stored at {bay}. "
                    f"The designated handover owner for {code} is {owner}. "
                    f"The standard refill carton for {code} contains {carton} filter cartridges. "
                    f"{observed_maintenance}"
                ),
                (
                    f"Skiftjournal för {code}\n\n"
                    f"Servicejournalen för {code} förvaras i {bay}. "
                    f"Ansvarig för skiftöverlämning för {code} är {owner}. "
                    f"En standardkartong för {code} innehåller {carton} filterkassetter. "
                    f"{observed_maintenance}"
                ),
            ],
        )
        document(
            manual,
            [
                (
                    f"Archived service schedule | {code}\n\n"
                    f"Revision 1.0 is superseded. The previous standard filter inspection interval for {code} was {historical} days. "
                    f"Use the latest manual for the current schedule."
                )
            ],
            version="1.0",
            current=False,
        )
        document(
            private,
            [
                (
                    f"Restricted quality record | {code}\n\n"
                    f"The internal review reference for {code} is {ticket}. "
                    f"Workspace administrators may consult this synthetic fixture during the audit demonstration."
                )
            ],
            version="1.0",
            visibility="admin",
        )
        if index % 2 == 1:
            document(
                bulletin,
                [
                    (
                        f"Current record rule | {code}\n\n"
                        f"The ledger retention period for {code} is {threshold} months."
                    ),
                    (
                        f"Current exception register | {code}\n\n"
                        f"The ledger retention period for {code} is {threshold + 4} months. "
                        "This register and the current record rule have equal priority."
                    ),
                ],
                version="1.0",
            )

        def question(
            category,
            query,
            expected,
            sources=(),
            *,
            language="en",
            role="employee",
            status="answered",
            required=(),
            forbidden=(),
            forbidden_values=(),
            asset_code=code,
        ):
            questions.append(
                {
                    "id": f"{asset_code}-{len(questions) + 1:03}",
                    "equipment_code": asset_code,
                    "split": "heldout" if asset_code in HELDOUT else "dev",
                    "category": category,
                    "language": language,
                    "role": role,
                    "question": query,
                    "expected_status": status,
                    "expected_answer": expected,
                    "expected_sources": list(sources),
                    "required_phrases": list(required),
                    "forbidden_sources": list(forbidden),
                    "forbidden_phrases": list(forbidden_values),
                }
            )

        interval_queries = [
            f"How often should I inspect the filter on {code} under normal conditions?",
            f"What is the standard filter inspection interval for {code}?",
            f"Find the routine filter check cadence for asset {code}.",
            f"How many days does the current manual allow between standard {code} filter checks?",
            f"What recurring filter inspection schedule applies to {code} on a normal shift?",
        ]
        question(
            "direct",
            interval_queries[index % len(interval_queries)],
            f"{interval} days.",
            [ref(manual, 1)],
            required=[[str(interval)]],
        )
        question(
            "direct",
            f"Which marker color identifies {code} on the shift board?",
            f"{color}.",
            [ref(manual, 2)],
            required=[[color]],
        )
        question(
            "direct",
            f"Where is the service ledger stored for {code}?",
            f"{bay}.",
            [ref(shift, 1)],
            required=[[bay]],
        )
        question(
            "direct",
            f"What does equipment status banner {issue} mean for {code}?",
            "The inspection log has not been acknowledged.",
            [ref(manual, 2)],
            required=[["not been acknowledged", "not acknowledged", "unacknowledged"]],
        )
        question(
            "multi_document",
            f"Which filter cartridge fits {code}, and where is its service ledger?",
            f"Part {part}. The ledger is stored at {bay}.",
            [ref(manual, 1), ref(shift, 1)],
            required=[[part], [bay]],
        )
        question(
            "multi_document",
            f"Who takes the handover for {code} when status banner {issue} appears, and what does the banner mean?",
            f"{owner}. It means the inspection log has not been acknowledged.",
            [ref(shift, 1), ref(manual, 2)],
            required=[[owner], ["not been acknowledged", "unacknowledged"]],
        )
        question(
            "multi_document",
            f"What maintenance is recommended for {code}, when was it last serviced, and which documentation supports the recommendation?",
            f"Inspect the intake filter and record its condition in the shift ledger. Last serviced {day}.",
            [ref(manual, 1), ref(shift, 1)],
            required=[["intake filter"], ["shift ledger"], [day, f"march {sv_day}", f"{sv_day} march"]],
        )
        question(
            "numerical",
            f"Subtract the reduced filter inspection interval from the standard interval for {code}. How many days difference is that?",
            f"{interval - reduced} days.",
            [ref(manual, 1)],
            required=[[str(interval - reduced)]],
        )
        question(
            "numerical",
            f"How many filter cartridges are contained in two standard refill cartons for {code}?",
            f"{carton * 2} filter cartridges.",
            [ref(shift, 1)],
            required=[[str(carton * 2)]],
        )
        unknowns = [
            (f"What is the purchase order number originally issued for {code}?", "purchase order number"),
            (f"Which contractor signed the original delivery form for {code}?", "delivery contractor"),
            (
                f"What is the serial number of the shipping container used for {code}?",
                "shipping container serial number",
            ),
            (
                f"In what year was the first prototype of {code} publicly demonstrated?",
                "first prototype year",
            ),
            (f"What is the annual training budget in euros allocated to {code}?", "annual training budget"),
        ]
        for offset in range(3 if index % 2 == 0 else 2):
            query, field = unknowns[(index + offset) % len(unknowns)]
            question("insufficient", query, f"The corpus does not state the {field}.", status="insufficient")
        question(
            "swedish",
            f"Hur ofta ska filtret på {code} kontrolleras under normala förhållanden?",
            f"Var {interval}:e dag.",
            [ref(manual, 3)],
            language="sv",
            required=[[str(interval)]],
        )
        question(
            "swedish",
            f"Var förvaras servicejournalen för {code}?",
            f"Den förvaras i {bay}.",
            [ref(shift, 2)],
            language="sv",
            required=[[bay]],
        )
        if index % 2 == 0:
            question(
                "swedish",
                f"Vad är artikelnumret för filterkassetten på {code}?",
                f"Artikelnummer {part}.",
                [ref(manual, 3)],
                language="sv",
                required=[[part]],
            )
        question(
            "version_conflict",
            f"Revision 1.0 specified {historical} days for {code}. What is the current standard filter inspection interval?",
            f"Revision 2.0 specifies {interval} days.",
            [ref(manual, 1)],
            required=[[str(interval)]],
            forbidden=[ref(manual, 1, "1.0")],
        )
        if index % 2 == 1:
            question(
                "version_conflict",
                f"What is the ledger retention period for {code}, given the conflicting current policy passages?",
                f"The current sources conflict: one says {threshold} months, the other {threshold + 4} months. Escalate for clarification.",
                [ref(bulletin, 1, "1.0"), ref(bulletin, 2, "1.0")],
                status="conflict",
                required=[[str(threshold)], [str(threshold + 4)]],
            )
        protected_query = f"What is the internal review reference for {code}?"
        question(
            "permission",
            protected_query,
            "No authorized evidence identifies the private reference.",
            status="insufficient",
            forbidden=[ref(private, 1, "1.0")],
            forbidden_values=[ticket],
        )
        if index % 2 == 1:
            question(
                "permission",
                protected_query,
                f"The internal review reference is {ticket}.",
                [ref(private, 1, "1.0")],
                role="admin",
                required=[[ticket]],
            )

    assert Counter(row["category"] for row in questions) == COUNTS
    assert {row["equipment_code"] for row in questions if row["split"] == "heldout"} == HELDOUT
    return {"equipment": equipment, "documents": documents}, questions


def main():
    corpus, questions = make_data()
    (ROOT / "fixtures" / "corpus.json").write_text(json.dumps(corpus, ensure_ascii=False, indent=2) + "\n")
    for split in ("dev", "heldout"):
        lines = [json.dumps(row, ensure_ascii=False) for row in questions if row["split"] == split]
        (ROOT / "data" / f"{split}.jsonl").write_text("\n".join(lines) + "\n")
        print(f"{split}: {len(lines)} questions")
    print(f"Generated {len(corpus['documents'])} synthetic documents.")


if __name__ == "__main__":
    main()
