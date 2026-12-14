


import streamlit as st
import sqlite3
import os
from datetime import datetime

# -------------------------------
# PAGE CONFIGURATION
# -------------------------------

st.set_page_config(
    page_title="Tree Alive Verification System",
    page_icon="🌳",
    layout="wide"
)

st.title("🌳 Tree Alive Verification System")
st.subheader("Team Nexora | Project Chittoor")

# -------------------------------
# DATABASE AND IMAGE FOLDERS
# -------------------------------

DB_NAME = "tree_records.db"
IMAGE_FOLDER = "tree_photos"

os.makedirs(IMAGE_FOLDER, exist_ok=True)

def connect_db():
    return sqlite3.connect(DB_NAME)

# Add image columns to an existing database
def setup_database():
    conn = connect_db()
    cursor = conn.cursor()

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS trees (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            tree_id TEXT UNIQUE,
            species TEXT NOT NULL,
            location TEXT NOT NULL,
            location_status TEXT NOT NULL,
            health TEXT NOT NULL,
            notes TEXT,
            created_at TEXT NOT NULL
        )
    """)

    cursor.execute("PRAGMA table_info(trees)")
    columns = [column[1] for column in cursor.fetchall()]

    if "image_path" not in columns:
        cursor.execute(
            "ALTER TABLE trees ADD COLUMN image_path TEXT"
        )

    if "image_status" not in columns:
        cursor.execute(
            "ALTER TABLE trees ADD COLUMN image_status TEXT"
        )

    conn.commit()
    conn.close()

setup_database()

# -------------------------------
# REGISTER TREE
# -------------------------------

def register_tree(species, location, location_status,
                  health, notes, image_path, image_status):

    conn = connect_db()
    cursor = conn.cursor()

    try:
        cursor.execute("""
            INSERT INTO trees (
                species, location, location_status,
                health, notes, created_at,
                image_path, image_status
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            species, location, location_status,
            health, notes, datetime.now().isoformat(),
            image_path, image_status
        ))

        record_number = cursor.lastrowid
        tree_id = f"TR-{record_number:06d}"

        cursor.execute("""
            UPDATE trees
            SET tree_id = ?
            WHERE id = ?
        """, (tree_id, record_number))

        conn.commit()
        return tree_id

    except sqlite3.Error as error:
        conn.rollback()
        st.error(f"Database error: {error}")
        return None

    finally:
        conn.close()

# -------------------------------
# FETCH SAVED RECORDS
# -------------------------------

def get_all_trees():
    conn = connect_db()
    cursor = conn.cursor()

    cursor.execute("""
        SELECT tree_id, species, location,
               location_status, health, notes,
               created_at, image_path, image_status
        FROM trees
        ORDER BY id DESC
    """)

    records = cursor.fetchall()
    conn.close()

    return records

# -------------------------------
# REGISTRATION FORM
# -------------------------------

st.header("Register a New Tree")

with st.form("tree_registration_form"):

    species = st.text_input(
        "Tree Species",
        placeholder="Example: Neem"
    )

    location_status = st.selectbox(
        "Location Type",
        [
            "Simulated Location",
            "Real Location (Permission Obtained)"
        ]
    )

    location = st.text_input(
        "Location Description",
        placeholder="Example: Demo Location A"
    )

    health = st.selectbox(
        "Initial Health",
        [
            "Healthy",
            "Needs Attention",
            "Poor",
            "Not Assessed"
        ]
    )

    notes = st.text_area("Additional Notes")

    st.subheader("Tree Photograph")

    image_file = st.file_uploader(
        "Upload a tree photograph",
        type=["jpg", "jpeg", "png"]
    )

    image_status = st.radio(
        "Image Type",
        [
            "Real Photograph (Permission Obtained)",
            "Simulated Image"
        ]
    )

    if image_file is not None:
        st.image(
            image_file,
            caption="Image Preview",
            width=300
        )

    submitted = st.form_submit_button(
        "Register Tree",
        use_container_width=True
    )

    if submitted:

        if not species.strip() or not location.strip():
            st.error(
                "Please enter both tree species and location."
            )

        elif image_file is not None and image_status == "Simulated Image":
            st.error(
                "Please select the real photograph option "
                "for an uploaded photograph. Use the simulated "
                "label only for a clearly identified simulated image."
            )

        else:
            saved_image_path = None

            if image_file is not None:
                file_extension = os.path.splitext(
                    image_file.name
                )[1].lower()

                # A temporary unique filename based on the next record
                conn = connect_db()
                cursor = conn.cursor()
                cursor.execute(
                    "SELECT COALESCE(MAX(id), 0) + 1 FROM trees"
                )
                next_id = cursor.fetchone()[0]
                conn.close()

                filename = f"TR-{next_id:06d}{file_extension}"
                saved_image_path = os.path.join(
                    IMAGE_FOLDER, filename
                )

                with open(saved_image_path, "wb") as file:
                    file.write(image_file.getbuffer())

            tree_id = register_tree(
                species.strip(),
                location.strip(),
                location_status,
                health,
                notes,
                saved_image_path,
                image_status if image_file else "No Image"
            )

            if tree_id:
                st.success(
                    f"Tree registered successfully! Tree ID: {tree_id}"
                )

# -------------------------------
# DISPLAY SAVED RECORDS
# -------------------------------

st.divider()

st.header("Saved Tree Records")

records = get_all_trees()

if records:

    for record in records:

        (
            tree_id, species, location,
            location_status, health, notes,
            created_at, image_path, image_status
        ) = record

        with st.expander(
            f"{tree_id} | {species}"
        ):

            st.write(f"**Tree ID:** {tree_id}")
            st.write(f"**Species:** {species}")
            st.write(f"**Location:** {location}")
            st.write(f"**Location Type:** {location_status}")
            st.write(f"**Initial Health:** {health}")
            st.write(f"**Notes:** {notes or 'None'}")
            st.write(f"**Registered At:** {created_at}")
            st.write(f"**Image Status:** {image_status or 'No Image'}")

            if image_path and os.path.exists(image_path):
                st.image(
                    image_path,
                    caption=f"Image for {tree_id}",
                    width=300
                )
            else:
                st.info("No photograph attached to this tree.")

else:
    st.info("No tree records registered yet.")

st.divider()

st.caption(
    "Team Nexora | Project Chittoor | "
    "Tree Alive Verification System"
)
