import streamlit as st
import sqlite3
from datetime import datetime
from contextlib import closing
from pathlib import Path
from PIL import Image
from io import BytesIO
from urllib.parse import urlsplit, urlunsplit, parse_qs, urlencode
import re

try:
    import qrcode
except ImportError:
    qrcode = None


# ==========================================
# 1. APPLICATION CONFIGURATION
# ==========================================

st.set_page_config(
    page_title="Tree Alive Verification System",
    page_icon="🌳",
    layout="wide"
)

st.title("🌳 Tree Alive Verification System")
st.subheader("Team Nexora | Project Chittoor")

st.info(
    "Use simulated locations and permitted sample "
    "photographs for prototype testing."
)

DB_NAME = Path(__file__).resolve().parent / "tavs_records.db"

SAMPLE_IMAGE = "Simulated / Sample Photograph"
REAL_IMAGE = "Real Photograph (Permission Obtained)"
SIMULATED_LOCATION = "Simulated Location"
REAL_LOCATION = "Real Location (Permission Obtained)"


# ==========================================
# 2. DATABASE INITIALIZATION
# ==========================================

def initialize_database():

    with closing(sqlite3.connect(DB_NAME)) as conn:

        conn.execute("PRAGMA foreign_keys = ON")

        conn.execute("""
            CREATE TABLE IF NOT EXISTS trees (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                tree_id TEXT UNIQUE,
                species TEXT NOT NULL,
                location_type TEXT NOT NULL,
                location TEXT NOT NULL,
                health TEXT NOT NULL,
                notes TEXT,
                image_status TEXT NOT NULL,
                image_data BLOB,
                registered_at TEXT NOT NULL
            )
        """)

        conn.execute("""
            CREATE TABLE IF NOT EXISTS inspections (
                inspection_id INTEGER PRIMARY KEY AUTOINCREMENT,
                tree_id TEXT NOT NULL REFERENCES trees(tree_id)
                    ON DELETE RESTRICT,
                inspected_at TEXT NOT NULL,
                health_status TEXT NOT NULL,
                observation TEXT NOT NULL,
                image_status TEXT NOT NULL,
                image_data BLOB NOT NULL
            )
        """)

        conn.execute("""
            CREATE INDEX IF NOT EXISTS idx_inspections_tree
            ON inspections(tree_id)
        """)

        conn.commit()


if (
    "tree_id" not in st.query_params
    and st.query_params.get("view") != "stakeholder"
):
    initialize_database()


# ==========================================
# 3. REGISTER TREE
# ==========================================

def register_tree(
    species,
    location_type,
    location,
    health,
    notes,
    image_status,
    image_data
):

    with closing(sqlite3.connect(DB_NAME)) as conn:

        conn.execute("PRAGMA foreign_keys = ON")

        with conn:

            cursor = conn.cursor()

            cursor.execute("""
                INSERT INTO trees (
                    species,
                    location_type,
                    location,
                    health,
                    notes,
                    image_status,
                    image_data,
                    registered_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                species,
                location_type,
                location,
                health,
                notes,
                image_status,
                image_data,
                datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            ))

            record_id = cursor.lastrowid
            tree_id = f"TR-{record_id:06d}"

            cursor.execute("""
                UPDATE trees
                SET tree_id = ?
                WHERE id = ?
            """, (tree_id, record_id))

    return tree_id


# ==========================================
# 4. GET SAVED TREE RECORDS
# ==========================================

def get_saved_trees():

    with closing(sqlite3.connect(DB_NAME)) as conn:

        conn.execute("PRAGMA foreign_keys = ON")
        conn.row_factory = sqlite3.Row

        return conn.execute("""
            SELECT *
            FROM trees
            ORDER BY id DESC
        """).fetchall()


# ==========================================
# 5. DELETE TREE RECORD
# ==========================================

def delete_tree(tree_id):

    with closing(sqlite3.connect(DB_NAME)) as conn:

        conn.execute("PRAGMA foreign_keys = ON")

        cursor = conn.execute("""
            DELETE FROM trees
            WHERE tree_id = ?
        """, (tree_id,))

        deleted = cursor.rowcount > 0
        conn.commit()

    return deleted


# ==========================================
# 6. SAVE INSPECTION
# ==========================================

def save_inspection(
    tree_id,
    health,
    observation,
    image_status,
    image_data
):

    with closing(sqlite3.connect(DB_NAME)) as conn:

        conn.execute("PRAGMA foreign_keys = ON")

        with conn:

            cursor = conn.execute("""
                INSERT INTO inspections (
                    tree_id,
                    inspected_at,
                    health_status,
                    observation,
                    image_status,
                    image_data
                )
                VALUES (?, ?, ?, ?, ?, ?)
            """, (
                tree_id,
                datetime.now().astimezone().isoformat(
                    timespec="seconds"
                ),
                health,
                observation,
                image_status,
                image_data
            ))

            return cursor.lastrowid


# ==========================================
# 7. GET INSPECTION HISTORY
# ==========================================

def get_inspections(tree_id):

    with closing(sqlite3.connect(DB_NAME)) as conn:

        conn.row_factory = sqlite3.Row

        return conn.execute("""
            SELECT *
            FROM inspections
            WHERE tree_id = ?
            ORDER BY inspection_id DESC
        """, (tree_id,)).fetchall()


# ==========================================
# 8. VALIDATE TREE ID OR QR RECORD URL
# ==========================================

def normalize_tree_reference(value):

    reference = (value or "").strip()

    try:

        if "://" in reference:

            parts = urlsplit(reference)

            if parts.scheme not in ("http", "https"):
                return None

            matches = parse_qs(parts.query).get("tree_id", [])

            if len(matches) != 1:
                return None

            reference = matches[0].strip()

    except ValueError:

        return None

    reference = reference.upper()

    if not re.fullmatch(r"TR-[0-9]{6,}", reference):
        return None

    return reference


# ==========================================
# 9. GENERATE STAKEHOLDER RECORD URL
# ==========================================

def build_stakeholder_url(base_url, tree_id):

    parts = urlsplit(base_url.strip())

    if (
        parts.scheme not in ("http", "https")
        or not parts.hostname
        or parts.username is not None
        or parts.password is not None
        or parts.query
        or parts.fragment
    ):

        raise ValueError(
            "Enter an HTTP(S) application URL "
            "without a query or fragment."
        )

    # Validate the port if provided.

    _ = parts.port

    if any(ch.isspace() for ch in parts.netloc):

        raise ValueError(
            "The application URL must not contain spaces."
        )

    tree_id = normalize_tree_reference(tree_id)

    if tree_id is None:

        raise ValueError("Invalid Tree ID.")

    path = parts.path.rstrip("/") + "/"

    return urlunsplit((
        parts.scheme,
        parts.netloc,
        path,
        urlencode({"tree_id": tree_id}),
        ""
    ))


# ==========================================
# 10. QR CODE GENERATION
# ==========================================

def make_tree_qr(payload):

    if qrcode is None:

        raise RuntimeError(
            'Install the QR package using pip install "qrcode[pil]".'
        )

    code = qrcode.QRCode(
        error_correction=qrcode.constants.ERROR_CORRECT_M,
        box_size=10,
        border=4
    )

    code.add_data(payload)
    code.make(fit=True)

    picture = code.make_image(
        fill_color="black",
        back_color="white"
    )

    buffer = BytesIO()

    picture.save(buffer, format="PNG")

    return buffer.getvalue()


# ==========================================
# 11. STAKEHOLDER DATABASE LOOKUP
# ==========================================

def fetch_stakeholder_record(tree_id):

    tree_id = normalize_tree_reference(tree_id)

    if tree_id is None:
        return None, []

    # Open the database in read-only mode.

    database_uri = DB_NAME.resolve().as_uri() + "?mode=ro"

    with closing(
        sqlite3.connect(database_uri, uri=True)
    ) as conn:

        conn.row_factory = sqlite3.Row

        tree = conn.execute("""
            SELECT
                tree_id,
                species,
                location_type,
                health,
                CASE
                    WHEN location_type = ?
                    THEN location
                    ELSE NULL
                END AS stakeholder_location
            FROM trees
            WHERE tree_id = ?
        """, (
            SIMULATED_LOCATION,
            tree_id
        )).fetchone()

        if tree is None:

            return None, []

        history = conn.execute("""
            SELECT
                inspection_id,
                inspected_at,
                health_status,
                image_status
            FROM inspections
            WHERE tree_id = ?
            ORDER BY inspection_id DESC
        """, (tree_id,)).fetchall()

        return tree, history


# ==========================================
# 12. STAKEHOLDER RECORD DISPLAY
# ==========================================

def render_stakeholder_record(reference):

    tree_id = normalize_tree_reference(reference)

    if tree_id is None:

        st.error(
            "Invalid Tree ID. Enter an ID such as "
            "TR-000001 or a valid tree record URL."
        )

        return

    try:

        tree, history = fetch_stakeholder_record(tree_id)

    except sqlite3.Error:

        st.error(
            "The tree database is unavailable. "
            "Please contact the application team."
        )

        return

    if tree is None:

        st.warning(
            f"No registered tree found for {tree_id}. "
            "Check the ID and try again."
        )

        return

    st.success(f"Matching record found: {tree_id}")

    st.subheader(tree["species"])

    st.write("**Tree ID:**", tree["tree_id"])

    st.write("**Location type:**", tree["location_type"])

    if tree["stakeholder_location"]:

        st.write(
            "**Location:**",
            tree["stakeholder_location"]
        )

    else:

        st.write(
            "**Location:**",
            "Exact location withheld for privacy"
        )

    if tree["location_type"] == SIMULATED_LOCATION:

        st.info(
            "Simulated tree record — prototype demonstration only."
        )

    if history:

        st.write(
            "**Latest recorded health status:**",
            history[0]["health_status"]
        )

    else:

        st.write(
            "**Initial registered health status:**",
            tree["health"]
        )

    st.metric("Total Inspections", len(history))

    st.subheader("Inspection History")

    if not history:

        st.info(
            "No inspections have been recorded for this tree yet."
        )

    for item in history:

        with st.container():

            st.markdown(
                f"**Inspection IN-{item['inspection_id']:06d}**"
            )

            st.write(
                "**Date and time:**",
                item["inspected_at"]
            )

            st.write(
                "**Health status:**",
                item["health_status"]
            )

            if (
                tree["location_type"] == SIMULATED_LOCATION
                or item["image_status"] == SAMPLE_IMAGE
            ):

                st.caption(
                    "Simulated inspection / sample evidence"
                )

            else:

                st.caption("Inspection recorded")

            st.divider()

    st.caption(
        "Read-only stakeholder view. "
        "Internal observations, photographs and exact real "
        "locations are not displayed. Recorded health "
        "is not independent proof of survival."
    )


# ==========================================
# 13. SIDEBAR NAVIGATION
# ==========================================

direct_stakeholder = (
    "tree_id" in st.query_params
    or st.query_params.get("view") == "stakeholder"
)

if direct_stakeholder:

    page = "Stakeholder Record Lookup"

else:

    st.sidebar.title("🌳 TAVS Navigation")

    page = st.sidebar.radio(
        "Select Page",
        [
            "Register Tree",
            "Saved Tree Records",
            "Delete Tree Record",
            "Tree Inspection",
            "Inspection History",
            "Generate Tree QR Code",
            "Stakeholder Record Lookup"
        ]
    )

    st.sidebar.divider()

    st.sidebar.write("**Team:** Nexora")
    st.sidebar.write("**Project:** Chittoor")
    st.sidebar.write("**Subtask:** 3.3")

    st.sidebar.caption("Updated Version 3.3")


if "form_version" not in st.session_state:

    st.session_state.form_version = 0


if (
    "success_message" in st.session_state
    and not direct_stakeholder
):

    st.success(
        st.session_state.pop("success_message")
    )


# ==========================================
# 14. REGISTER TREE PAGE
# ==========================================

if page == "Register Tree":

    st.header("Register a New Tree")

    version = st.session_state.form_version

    species = st.text_input(
        "Tree Species *",
        placeholder="Example: Mango",
        key=f"species_{version}"
    )

    location_type = st.selectbox(
        "Location Type",
        [
            SIMULATED_LOCATION,
            REAL_LOCATION
        ],
        index=0,
        key=f"location_type_{version}"
    )

    location = st.text_input(
        "Location Description *",
        placeholder="Example: Test Location A",
        key=f"location_{version}"
    )

    health = st.selectbox(
        "Initial Health",
        [
            "Healthy",
            "Needs Attention",
            "Poor",
            "Not Assessed"
        ],
        key=f"health_{version}"
    )

    notes = st.text_area(
        "Observation Notes",
        placeholder="Example: TEST-01",
        key=f"notes_{version}"
    )

    st.subheader("📷 Photograph Attachment")

    uploaded_image = st.file_uploader(
        "Upload Tree Photograph (Optional)",
        type=["jpg", "jpeg", "png", "webp"],
        key=f"image_{version}"
    )

    image_data = None
    image_status = "No Photograph Attached"
    valid_image = True

    if uploaded_image is not None:

        image_status = st.selectbox(
            "Image Status",
            [
                SAMPLE_IMAGE,
                REAL_IMAGE
            ],
            index=0,
            key=f"image_status_{version}"
        )

        try:

            image_data = uploaded_image.getvalue()

            with Image.open(BytesIO(image_data)) as img:

                img.verify()

            st.image(
                image_data,
                caption="Image Preview",
                width=350
            )

        except Exception:

            valid_image = False
            image_data = None

            st.error(
                "Invalid image. Please upload a valid photograph."
            )

        if image_status == SAMPLE_IMAGE:

            st.info(
                "Sample photograph accepted for simulated testing."
            )

        else:

            st.warning(
                "Use real photograph status only when "
                "permission has been obtained."
            )

    else:

        st.info(
            "No photograph attached. Photograph upload is optional."
        )

    permission_confirmed = True

    if (
        location_type == REAL_LOCATION
        or image_status == REAL_IMAGE
    ):

        permission_confirmed = st.checkbox(
            "I confirm that permission has been obtained "
            "to use the real data.",
            key=f"permission_{version}"
        )

    if st.button(
        "Register Tree",
        type="primary",
        use_container_width=True
    ):

        if not species.strip():

            st.error(
                "Tree Species is required. "
                "Please enter the tree species."
            )

        elif not location.strip():

            st.error(
                "Location Description is required. "
                "Please enter the tree location."
            )

        elif not valid_image:

            st.error("Please upload a valid photograph.")

        elif not permission_confirmed:

            st.error(
                "Please confirm permission for the selected real data."
            )

        else:

            try:

                tree_id = register_tree(
                    species.strip(),
                    location_type,
                    location.strip(),
                    health,
                    notes.strip(),
                    image_status,
                    image_data
                )

                st.success(
                    f"Tree registered successfully! Tree ID: {tree_id}"
                )

                st.balloons()

            except sqlite3.Error as error:

                st.error(f"Database error: {error}")

    if st.button("Clear Form / Register Another Tree"):

        st.session_state.form_version += 1

        st.rerun()


# ==========================================
# 15. SAVED TREE RECORDS PAGE
# ==========================================

elif page == "Saved Tree Records":

    st.header("📘 Saved Tree Records")

    records = get_saved_trees()

    st.metric("Total Registered Trees", len(records))

    if not records:

        st.warning("No saved tree records found.")

    else:

        search = st.text_input(
            "Search by Tree ID or Species"
        ).strip().lower()

        filtered_records = [
            tree for tree in records
            if search in tree["tree_id"].lower()
            or search in tree["species"].lower()
        ]

        if not filtered_records:

            st.warning("No matching records found.")

        for tree in filtered_records:

            with st.expander(
                f"{tree['tree_id']} | {tree['species']}"
            ):

                col1, col2 = st.columns(2)

                with col1:

                    st.write(
                        "**Tree ID:**",
                        tree["tree_id"]
                    )

                    st.write(
                        "**Species:**",
                        tree["species"]
                    )

                    st.write(
                        "**Location:**",
                        tree["location"]
                    )

                    st.write(
                        "**Location Type:**",
                        tree["location_type"]
                    )

                    st.write(
                        "**Initial Health:**",
                        tree["health"]
                    )

                    st.write(
                        "**Notes:**",
                        tree["notes"] or "None"
                    )

                    st.write(
                        "**Registered At:**",
                        tree["registered_at"]
                    )

                    st.write(
                        "**Image Status:**",
                        tree["image_status"]
                    )

                with col2:

                    if tree["image_data"]:

                        st.image(
                            tree["image_data"],
                            caption=(
                                "Saved Photograph - "
                                + tree["tree_id"]
                            ),
                            width=350
                        )

                    else:

                        st.info("No photograph attached.")

                if (
                    tree["location_type"] == SIMULATED_LOCATION
                    or tree["image_status"] == SAMPLE_IMAGE
                ):

                    st.caption(
                        "Simulated test record. Not evidence of "
                        "actual tree planting or survival."
                    )


# ==========================================
# 16. DELETE TREE RECORD PAGE
# ==========================================

elif page == "Delete Tree Record":

    st.header("🗑️ Delete Tree Record")

    records = get_saved_trees()

    if not records:

        st.info("No tree records available to delete.")

    else:

        tree_options = {
            f"{tree['tree_id']} | {tree['species']}": tree
            for tree in records
        }

        selected = st.selectbox(
            "Select Tree to Delete",
            list(tree_options.keys())
        )

        selected_tree = tree_options[selected]

        selected_id = selected_tree["tree_id"]

        st.subheader("Selected Tree Details")

        st.write(
            "**Tree ID:**",
            selected_id
        )

        st.write(
            "**Species:**",
            selected_tree["species"]
        )

        st.write(
            "**Location:**",
            selected_tree["location"]
        )

        st.write(
            "**Initial Health:**",
            selected_tree["health"]
        )

        st.write(
            "**Image Status:**",
            selected_tree["image_status"]
        )

        if selected_tree["image_data"]:

            st.image(
                selected_tree["image_data"],
                caption="Associated Photograph",
                width=250
            )

        st.warning(
            "This action permanently removes the selected "
            "record and its stored photograph from the application."
        )

        confirm = st.checkbox(
            "I confirm that I want to delete this tree record.",
            key=f"confirm_{selected_id}"
        )

        if st.button(
            "Delete Tree Record",
            type="primary",
            disabled=not confirm
        ):

            try:

                if delete_tree(selected_id):

                    st.session_state["success_message"] = (
                        f"Tree {selected_id} deleted successfully!"
                    )

                    st.rerun()

                else:

                    st.error("Tree record not found.")

            except sqlite3.IntegrityError:

                st.error(
                    "This tree has inspection history "
                    "and cannot be deleted."
                )

            except sqlite3.Error as error:

                st.error(f"Database error: {error}")


# ==========================================
# 17. TREE INSPECTION PAGE
# ==========================================

elif page == "Tree Inspection":

    st.header("Tree Inspection")

    records = get_saved_trees()

    if not records:

        st.warning(
            "Register a tree before recording an inspection."
        )

    else:

        options = {
            tree["tree_id"]: tree
            for tree in records
        }

        selected_id = st.selectbox(
            "Select Tree ID",
            list(options),
            format_func=lambda tid: (
                f"{tid} | {options[tid]['species']}"
            )
        )

        tree = options[selected_id]

        st.write("**Species:**", tree["species"])
        st.write("**Location:**", tree["location"])
        st.write("**Location Type:**", tree["location_type"])
        st.write("**Initial Health:**", tree["health"])

        st.caption(
            "Inspection date and time are recorded "
            "automatically when saved."
        )

        version = st.session_state.get(
            "inspection_version",
            0
        )

        key = f"inspection_{selected_id}_{version}"

        health = st.selectbox(
            "Current Health Status",
            [
                "Healthy",
                "Needs Attention",
                "Poor",
                "Not Assessed"
            ],
            index=3,
            key=key + "_health"
        )

        observation = st.text_area(
            "Observation *",
            key=key + "_notes"
        )

        upload = st.file_uploader(
            "Inspection Photograph *",
            type=["jpg", "jpeg", "png", "webp"],
            key=key + "_photo"
        )

        data = None
        status = SAMPLE_IMAGE

        if upload is not None:

            status = st.selectbox(
                "Image Status",
                [
                    SAMPLE_IMAGE,
                    REAL_IMAGE
                ],
                key=key + "_status"
            )

            try:

                candidate = upload.getvalue()

                with Image.open(BytesIO(candidate)) as img:

                    img.verify()

                st.image(
                    candidate,
                    caption=status,
                    width=250
                )

                data = candidate

            except Exception:

                st.error(
                    "Invalid photograph. "
                    "Please upload a valid image."
                )

        permission = True

        if (
            status == REAL_IMAGE
            or tree["location_type"] == REAL_LOCATION
        ):

            permission = st.checkbox(
                "I confirm permission to use the real data.",
                key=key + "_permission"
            )

        if st.button(
            "Save Inspection",
            type="primary",
            use_container_width=True
        ):

            if not observation.strip():

                st.error("Please enter an observation.")

            elif data is None:

                st.error(
                    "Please upload a valid inspection photograph."
                )

            elif not permission:

                st.error("Please confirm permission.")

            else:

                try:

                    iid = save_inspection(
                        selected_id,
                        health,
                        observation.strip(),
                        status,
                        data
                    )

                    st.session_state["success_message"] = (
                        f"Inspection IN-{iid:06d} "
                        f"saved successfully for {selected_id}!"
                    )

                    st.session_state["inspection_version"] = (
                        version + 1
                    )

                    st.rerun()

                except sqlite3.Error as error:

                    st.error(
                        f"Unable to save inspection: {error}"
                    )


# ==========================================
# 18. INSPECTION HISTORY PAGE
# ==========================================

elif page == "Inspection History":

    st.header("Inspection History")

    records = get_saved_trees()

    if not records:

        st.info("No registered trees found.")

    else:

        options = {
            tree["tree_id"]: tree
            for tree in records
        }

        selected_id = st.selectbox(
            "Select Tree ID",
            list(options),
            format_func=lambda tid: (
                f"{tid} | {options[tid]['species']}"
            )
        )

        history = get_inspections(selected_id)

        st.metric("Total Inspections", len(history))

        if not history:

            st.info(
                "No inspections recorded for this tree."
            )

        for record in history:

            with st.expander(
                f"IN-{record['inspection_id']:06d} | "
                f"{record['inspected_at']}"
            ):

                st.write(
                    "**Tree ID:**",
                    record["tree_id"]
                )

                st.write(
                    "**Health Status:**",
                    record["health_status"]
                )

                st.write(
                    "**Observation:**",
                    record["observation"]
                )

                st.write(
                    "**Image Status:**",
                    record["image_status"]
                )

                st.image(
                    record["image_data"],
                    width=250
                )

                if (
                    record["image_status"] == SAMPLE_IMAGE
                    or options[selected_id]["location_type"]
                    == SIMULATED_LOCATION
                ):

                    st.caption(
                        "Simulated test record. "
                        "Not evidence of actual tree survival."
                    )


# ==========================================
# 19. GENERATE TREE QR CODE PAGE
#     SUBTASK 3.3
# ==========================================

elif page == "Generate Tree QR Code":

    st.header("Generate Tree QR Code")

    st.caption(
        "Select a registered tree to create a QR code "
        "linked to its unique Tree ID."
    )

    records = get_saved_trees()

    if not records:

        st.info(
            "Register a tree before generating a QR code."
        )

    else:

        options = {
            tree["tree_id"]: tree
            for tree in records
        }

        selected_id = st.selectbox(
            "Select Tree ID",
            list(options),
            format_func=lambda tid: (
                f"{tid} | {options[tid]['species']}"
            ),
            key="qr_tree_id"
        )

        st.write(
            "**Tree ID:**",
            selected_id
        )

        st.write(
            "**Species:**",
            options[selected_id]["species"]
        )

        qr_type = st.radio(
            "QR code type",
            [
                "Record link (opens stakeholder view)",
                "Tree ID (manual lookup)"
            ],
            key="qr_type"
        )

        record_url = None
        payload = selected_id

        if qr_type == "Record link (opens stakeholder view)":

            base_url = st.text_input(
                "Application base URL",
                value="http://localhost:8501",
                help=(
                    "Use the Local URL from your Streamlit "
                    "terminal for PC testing. Use its Network "
                    "URL for an authorized phone on the same network."
                )
            )

            try:

                record_url = build_stakeholder_url(
                    base_url,
                    selected_id
                )

                payload = record_url

            except (ValueError, TypeError) as error:

                payload = None

                st.error(str(error))

            st.caption(
                "A localhost link opens only on the computer "
                "running TAVS. For phone scanning, use a reachable "
                "Network URL. Do not expose this prototype publicly."
            )

        else:

            st.caption(
                "Scan the QR code to read the Tree ID, "
                "then enter that ID in Stakeholder Record Lookup."
            )

        if payload:

            st.write("**QR code content:**")

            st.code(
                payload,
                language=None
            )

            try:

                qr_png = make_tree_qr(payload)

                st.image(
                    qr_png,
                    caption=f"QR code for {selected_id}",
                    width=260
                )

                st.download_button(
                    "Download QR Code (PNG)",
                    data=qr_png,
                    file_name=f"{selected_id}_QR.png",
                    mime="image/png"
                )

            except RuntimeError as error:

                st.error(str(error))

            if record_url:

                st.link_button(
                    "Open Stakeholder Record",
                    record_url
                )

                st.caption(
                    "The link opens the matching record in "
                    "a separate browser tab."
                )

            st.caption(
                "Software prototype — displaying the generated "
                "code is sufficient; printing or attaching "
                "it to a tree is optional."
            )


# ==========================================
# 20. STAKEHOLDER RECORD LOOKUP PAGE
#     SUBTASK 3.3
# ==========================================

elif page == "Stakeholder Record Lookup":

    st.header("Stakeholder Record Lookup")

    st.caption(
        "Read-only access to the selected tree's "
        "identity and linked inspection history."
    )

    if (
        direct_stakeholder
        and "tree_id" in st.query_params
    ):

        query_ids = st.query_params.get_all("tree_id")

        if len(query_ids) == 1:

            render_stakeholder_record(query_ids[0])

        else:

            st.error(
                "The link must contain exactly one Tree ID."
            )

    else:

        with st.form("stakeholder_lookup_form"):

            reference = st.text_input(
                "Tree ID or QR record URL",
                placeholder="TR-000001"
            )

            submitted = st.form_submit_button(
                "Find Tree Record",
                type="primary",
                use_container_width=True
            )

        if submitted:

            render_stakeholder_record(reference)

        else:

            st.info(
                "Enter the Tree ID from a QR code "
                "or a registered tree record."
            )


# ==========================================
# 21. FOOTER
# ==========================================

st.divider()

st.caption(
    "Team Nexora | Project Chittoor | "
    "Tree Alive Verification System"
)

st.caption(
    "Prototype demonstration only. "
    "Simulated records do not represent actual "
    "planted trees or verified survival."
)

           