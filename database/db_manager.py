import sqlite3
import uuid
import json
from pathlib import Path
from datetime import datetime, timezone
from contextlib import contextmanager

BASE_DIR = Path(__file__).resolve().parent.parent
DATABASE_DIR = BASE_DIR / "database"
DATABASE_PATH = DATABASE_DIR / "april_gpt.db"

def current_timestamp():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")

def generate_id():
    return str(uuid.uuid4())

def encode_json(value):
    return json.dumps(value, ensure_ascii=False)

def decode_json(value, default=None):
    if value is None:
        return default
    try:
        return json.loads(value)
    except (TypeError, json.JSONDecodeError):
        return default

def column_exists(conn, table_name, column_name):
    rows = conn.execute(f"PRAGMA table_info({table_name})").fetchall()
    return any(row["name"] == column_name for row in rows)

def ensure_column(conn, table_name, column_name, definition):
    if not column_exists(conn, table_name, column_name):
        conn.execute(f"ALTER TABLE {table_name} ADD COLUMN {column_name} {definition}")

def normalize_limit(limit, default=50, maximum=500):
    try:
        limit = int(limit)
    except (TypeError, ValueError):
        return default
    return max(1, min(limit, maximum))

def table_exists(conn, table_name):
    row = conn.execute("SELECT name FROM sqlite_master WHERE type='table' AND name=?", (table_name,)).fetchone()
    return row is not None

@contextmanager
def get_connection():
    DATABASE_DIR.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(str(DATABASE_PATH), timeout=30)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    connection.execute("PRAGMA busy_timeout = 30000")
    try:
        yield connection
        connection.commit()
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()

def migrate_database(conn):
    if table_exists(conn, "conversations"):
        ensure_column(conn, "conversations", "user_id", "TEXT")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_conversations_user ON conversations(user_id, updated_at DESC)")
    if table_exists(conn, "projects"):
        ensure_column(conn, "projects", "user_id", "TEXT")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_projects_user ON projects(user_id, updated_at DESC)")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_projects_conversation ON projects(conversation_id)")
    if table_exists(conn, "messages"):
        conn.execute("CREATE INDEX IF NOT EXISTS idx_messages_conversation ON messages(conversation_id, id)")
    if table_exists(conn, "project_tasks"):
        conn.execute("CREATE INDEX IF NOT EXISTS idx_tasks_project ON project_tasks(project_id, stage_number)")
    if table_exists(conn, "project_files"):
        conn.execute("CREATE INDEX IF NOT EXISTS idx_files_project ON project_files(project_id)")
    if table_exists(conn, "project_memory"):
        conn.execute("CREATE INDEX IF NOT EXISTS idx_memory_project ON project_memory(project_id, importance)")
    if table_exists(conn, "knowledge_documents"):
        conn.execute("CREATE INDEX IF NOT EXISTS idx_documents_title ON knowledge_documents(title)")
    if table_exists(conn, "users"):
        ensure_column(conn, "users", "email", "TEXT")
        ensure_column(conn, "users", "email_verified", "INTEGER NOT NULL DEFAULT 0")

def init_db():
    with get_connection() as conn:
        conn.executescript("""
            CREATE TABLE IF NOT EXISTS conversations (
                id TEXT PRIMARY KEY,
                title TEXT NOT NULL DEFAULT 'Percakapan baru',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                user_id TEXT
            );
            CREATE TABLE IF NOT EXISTS messages (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                conversation_id TEXT NOT NULL,
                role TEXT NOT NULL CHECK(role IN ('user', 'model')),
                content TEXT NOT NULL,
                created_at TEXT NOT NULL,
                FOREIGN KEY(conversation_id) REFERENCES conversations(id) ON DELETE CASCADE
            );
            CREATE TABLE IF NOT EXISTS projects (
                id TEXT PRIMARY KEY,
                conversation_id TEXT,
                name TEXT NOT NULL,
                description TEXT DEFAULT '',
                tech_stack TEXT DEFAULT '[]',
                folder_structure TEXT DEFAULT '',
                current_stage TEXT DEFAULT '',
                status TEXT NOT NULL DEFAULT 'active',
                summary TEXT DEFAULT '',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                user_id TEXT,
                FOREIGN KEY(conversation_id) REFERENCES conversations(id) ON DELETE SET NULL
            );
            CREATE TABLE IF NOT EXISTS project_tasks (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                project_id TEXT NOT NULL,
                stage_number INTEGER NOT NULL DEFAULT 1,
                title TEXT NOT NULL,
                description TEXT DEFAULT '',
                status TEXT NOT NULL DEFAULT 'pending',
                notes TEXT DEFAULT '',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                FOREIGN KEY(project_id) REFERENCES projects(id) ON DELETE CASCADE
            );
            CREATE TABLE IF NOT EXISTS project_files (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                project_id TEXT NOT NULL,
                file_path TEXT NOT NULL,
                purpose TEXT DEFAULT '',
                status TEXT NOT NULL DEFAULT 'planned',
                notes TEXT DEFAULT '',
                updated_at TEXT NOT NULL,
                UNIQUE(project_id, file_path),
                FOREIGN KEY(project_id) REFERENCES projects(id) ON DELETE CASCADE
            );
            CREATE TABLE IF NOT EXISTS project_memory (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                project_id TEXT NOT NULL,
                memory_type TEXT NOT NULL DEFAULT 'general',
                content TEXT NOT NULL,
                importance INTEGER NOT NULL DEFAULT 3,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                FOREIGN KEY(project_id) REFERENCES projects(id) ON DELETE CASCADE
            );
            CREATE TABLE IF NOT EXISTS knowledge_documents (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                title TEXT NOT NULL,
                source TEXT DEFAULT '',
                content TEXT NOT NULL,
                metadata_json TEXT DEFAULT '{}',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );
        """)
        migrate_database(conn)
    print("APRIL GPT DATABASE INITIALIZED - Powered by. MR ONE")
    print("DATABASE:", DATABASE_PATH)
    return True

def delete_all_user_data(user_id):
    if not user_id:
        return False
    with get_connection() as conn:
        project_rows = conn.execute("SELECT id FROM projects WHERE user_id = ?", (user_id,)).fetchall()
        project_ids = [r["id"] for r in project_rows]
        for pid in project_ids:
            conn.execute("DELETE FROM project_tasks WHERE project_id = ?", (pid,))
            conn.execute("DELETE FROM project_files WHERE project_id = ?", (pid,))
            conn.execute("DELETE FROM project_memory WHERE project_id = ?", (pid,))
        conn.execute("DELETE FROM projects WHERE user_id = ?", (user_id,))
        conv_rows = conn.execute("SELECT id FROM conversations WHERE user_id = ?", (user_id,)).fetchall()
        for conv in conv_rows:
            conn.execute("DELETE FROM messages WHERE conversation_id = ?", (conv["id"],))
        conn.execute("DELETE FROM conversations WHERE user_id = ?", (user_id,))
        if table_exists(conn, "otp_codes"):
            user_row = conn.execute("SELECT email FROM users WHERE id = ?", (user_id,)).fetchone()
            if user_row and user_row["email"]:
                conn.execute("DELETE FROM otp_codes WHERE email = ?", (user_row["email"],))
        conn.execute("DELETE FROM users WHERE id = ?", (user_id,))
    return True

def create_conversation(title="Percakapan baru", user_id=None):
    conversation_id = generate_id()
    timestamp = current_timestamp()
    title = str(title).strip() if title else "Percakapan baru"
    with get_connection() as conn:
        conn.execute("INSERT INTO conversations (id, title, created_at, updated_at, user_id) VALUES (?, ?, ?, ?, ?)", (conversation_id, title, timestamp, timestamp, user_id))
    return conversation_id

def get_conversation(conversation_id, user_id=None):
    with get_connection() as conn:
        if user_id is None:
            row = conn.execute("SELECT * FROM conversations WHERE id = ?", (conversation_id,)).fetchone()
        else:
            row = conn.execute("SELECT * FROM conversations WHERE id = ? AND user_id = ?", (conversation_id, user_id)).fetchone()
    return dict(row) if row else None

def get_all_conversations(limit=50, user_id=None):
    limit = normalize_limit(limit)
    with get_connection() as conn:
        if user_id is None:
            rows = conn.execute("SELECT * FROM conversations ORDER BY updated_at DESC LIMIT ?", (limit,)).fetchall()
        else:
            rows = conn.execute("SELECT * FROM conversations WHERE user_id = ? ORDER BY updated_at DESC LIMIT ?", (user_id, limit)).fetchall()
    return [dict(row) for row in rows]

def update_conversation_title(conversation_id, title, user_id=None):
    if not title or not str(title).strip():
        return False
    timestamp = current_timestamp()
    with get_connection() as conn:
        if user_id is None:
            cursor = conn.execute("UPDATE conversations SET title = ?, updated_at = ? WHERE id = ?", (str(title).strip(), timestamp, conversation_id))
        else:
            cursor = conn.execute("UPDATE conversations SET title = ?, updated_at = ? WHERE id = ? AND user_id = ?", (str(title).strip(), timestamp, conversation_id, user_id))
    return cursor.rowcount > 0

def delete_conversation(conversation_id, user_id=None):
    with get_connection() as conn:
        if user_id is None:
            cursor = conn.execute("DELETE FROM conversations WHERE id = ?", (conversation_id,))
        else:
            cursor = conn.execute("DELETE FROM conversations WHERE id = ? AND user_id = ?", (conversation_id, user_id))
    return cursor.rowcount > 0

def save_message(conversation_id, role, content, user_id=None):
    if role not in ("user", "model"):
        raise ValueError("Role harus user atau model.")
    if not isinstance(content, str) or not content.strip():
        raise ValueError("Isi pesan tidak boleh kosong.")
    timestamp = current_timestamp()
    with get_connection() as conn:
        if user_id is None:
            conversation = conn.execute("SELECT id FROM conversations WHERE id = ?", (conversation_id,)).fetchone()
        else:
            conversation = conn.execute("SELECT id FROM conversations WHERE id = ? AND user_id = ?", (conversation_id, user_id)).fetchone()
        if not conversation:
            raise ValueError("Percakapan tidak ditemukan atau bukan milik akun ini.")
        cursor = conn.execute("INSERT INTO messages (conversation_id, role, content, created_at) VALUES (?, ?, ?, ?)", (conversation_id, role, content, timestamp))
        conn.execute("UPDATE conversations SET updated_at = ? WHERE id = ?", (timestamp, conversation_id))
        message_id = cursor.lastrowid
    return message_id

def get_conversation_messages(conversation_id, limit=100, user_id=None):
    limit = normalize_limit(limit, default=100, maximum=1000)
    with get_connection() as conn:
        if user_id is not None:
            conversation = conn.execute("SELECT id FROM conversations WHERE id = ? AND user_id = ?", (conversation_id, user_id)).fetchone()
            if not conversation:
                return []
        rows = conn.execute("SELECT * FROM (SELECT * FROM messages WHERE conversation_id = ? ORDER BY id DESC LIMIT ?) ORDER BY id ASC", (conversation_id, limit)).fetchall()
    return [dict(row) for row in rows]

def create_project(name, description="", tech_stack=None, conversation_id=None, user_id=None):
    if not name or not name.strip():
        raise ValueError("Nama proyek wajib diisi.")
    project_id = generate_id()
    timestamp = current_timestamp()
    if tech_stack is None:
        tech_stack = []
    with get_connection() as conn:
        if conversation_id and user_id is not None:
            conversation = conn.execute("SELECT id FROM conversations WHERE id = ? AND user_id = ?", (conversation_id, user_id)).fetchone()
            if not conversation:
                raise ValueError("Percakapan tidak ditemukan atau bukan milik akun ini.")
        conn.execute("INSERT INTO projects (id, conversation_id, name, description, tech_stack, created_at, updated_at, user_id) VALUES (?, ?, ?, ?, ?, ?, ?, ?)", (project_id, conversation_id, name.strip(), description, encode_json(tech_stack), timestamp, timestamp, user_id))
    return project_id

def get_project(project_id, user_id=None):
    with get_connection() as conn:
        if user_id is None:
            row = conn.execute("SELECT * FROM projects WHERE id = ?", (project_id,)).fetchone()
        else:
            row = conn.execute("SELECT * FROM projects WHERE id = ? AND user_id = ?", (project_id, user_id)).fetchone()
    if not row:
        return None
    project = dict(row)
    project["tech_stack"] = decode_json(project["tech_stack"], [])
    return project

def get_all_projects(user_id=None):
    with get_connection() as conn:
        if user_id is None:
            rows = conn.execute("SELECT * FROM projects ORDER BY updated_at DESC").fetchall()
        else:
            rows = conn.execute("SELECT * FROM projects WHERE user_id = ? ORDER BY updated_at DESC", (user_id,)).fetchall()
    projects = []
    for row in rows:
        project = dict(row)
        project["tech_stack"] = decode_json(project["tech_stack"], [])
        projects.append(project)
    return projects

def update_project(project_id, user_id=None, **fields):
    allowed_fields = {"name", "description", "tech_stack", "folder_structure", "current_stage", "status", "summary", "conversation_id"}
    updates = {}
    for key, value in fields.items():
        if key not in allowed_fields:
            continue
        if key == "tech_stack":
            value = encode_json(value if value is not None else [])
        updates[key] = value
    if not updates:
        return False
    updates["updated_at"] = current_timestamp()
    with get_connection() as conn:
        if "conversation_id" in updates:
            conversation_id = updates["conversation_id"]
            if conversation_id and user_id is not None:
                conversation = conn.execute("SELECT id FROM conversations WHERE id = ? AND user_id = ?", (conversation_id, user_id)).fetchone()
                if not conversation:
                    return False
        columns = ", ".join(f"{column} = ?" for column in updates.keys())
        values = list(updates.values())
        values.append(project_id)
        if user_id is None:
            cursor = conn.execute(f"UPDATE projects SET {columns} WHERE id = ?", values)
        else:
            values.append(user_id)
            cursor = conn.execute(f"UPDATE projects SET {columns} WHERE id = ? AND user_id = ?", values)
    return cursor.rowcount > 0

def delete_project(project_id, user_id=None):
    with get_connection() as conn:
        if user_id is None:
            cursor = conn.execute("DELETE FROM projects WHERE id = ?", (project_id,))
        else:
            cursor = conn.execute("DELETE FROM projects WHERE id = ? AND user_id = ?", (project_id, user_id))
    return cursor.rowcount > 0

def add_project_task(project_id, stage_number, title, description="", user_id=None):
    if not title or not str(title).strip():
        raise ValueError("Judul tugas wajib diisi.")
    timestamp = current_timestamp()
    with get_connection() as conn:
        if user_id is not None:
            project = conn.execute("SELECT id FROM projects WHERE id = ? AND user_id = ?", (project_id, user_id)).fetchone()
            if not project:
                raise ValueError("Proyek tidak ditemukan atau bukan milik akun ini.")
        cursor = conn.execute("INSERT INTO project_tasks (project_id, stage_number, title, description, status, created_at, updated_at) VALUES (?, ?, ?, ?, 'pending', ?, ?)", (project_id, stage_number, str(title).strip(), description, timestamp, timestamp))
        task_id = cursor.lastrowid
    return task_id

def update_project_task(task_id, status=None, notes=None, title=None, description=None, user_id=None):
    supplied_fields = {"status": status, "notes": notes, "title": title, "description": description}
    updates = {key: value for key, value in supplied_fields.items() if value is not None}
    if not updates:
        return False
    if "title" in updates and not str(updates["title"]).strip():
        return False
    updates["updated_at"] = current_timestamp()
    with get_connection() as conn:
        if user_id is None:
            task = conn.execute("SELECT id FROM project_tasks WHERE id = ?", (task_id,)).fetchone()
        else:
            task = conn.execute("SELECT tasks.id FROM project_tasks AS tasks INNER JOIN projects AS projects ON projects.id = tasks.project_id WHERE tasks.id = ? AND projects.user_id = ?", (task_id, user_id)).fetchone()
        if not task:
            return False
        columns = ", ".join(f"{column} = ?" for column in updates.keys())
        values = list(updates.values())
        values.append(task_id)
        cursor = conn.execute(f"UPDATE project_tasks SET {columns} WHERE id = ?", values)
    return cursor.rowcount > 0

def get_project_tasks(project_id, user_id=None):
    with get_connection() as conn:
        if user_id is not None:
            project = conn.execute("SELECT id FROM projects WHERE id = ? AND user_id = ?", (project_id, user_id)).fetchone()
            if not project:
                return []
        rows = conn.execute("SELECT * FROM project_tasks WHERE project_id = ? ORDER BY stage_number ASC, id ASC", (project_id,)).fetchall()
    return [dict(row) for row in rows]

def save_project_file(project_id, file_path, purpose="", status="planned", notes="", user_id=None):
    if not file_path or not str(file_path).strip():
        raise ValueError("Path file wajib diisi.")
    timestamp = current_timestamp()
    with get_connection() as conn:
        if user_id is not None:
            project = conn.execute("SELECT id FROM projects WHERE id = ? AND user_id = ?", (project_id, user_id)).fetchone()
            if not project:
                raise ValueError("Proyek tidak ditemukan atau bukan milik akun ini.")
        conn.execute("INSERT INTO project_files (project_id, file_path, purpose, status, notes, updated_at) VALUES (?, ?, ?, ?, ?, ?) ON CONFLICT(project_id, file_path) DO UPDATE SET purpose = excluded.purpose, status = excluded.status, notes = excluded.notes, updated_at = excluded.updated_at", (project_id, str(file_path).strip(), purpose, status, notes, timestamp))
    return True

def get_project_files(project_id, user_id=None):
    with get_connection() as conn:
        if user_id is not None:
            project = conn.execute("SELECT id FROM projects WHERE id = ? AND user_id = ?", (project_id, user_id)).fetchone()
            if not project:
                return []
        rows = conn.execute("SELECT * FROM project_files WHERE project_id = ? ORDER BY file_path ASC", (project_id,)).fetchall()
    return [dict(row) for row in rows]

def add_project_memory(project_id, content, memory_type="general", importance=3, user_id=None):
    if not content or not content.strip():
        raise ValueError("Isi memori tidak boleh kosong.")
    if not isinstance(importance, int) or not 1 <= importance <= 5:
        raise ValueError("Importance harus berupa angka 1 sampai 5.")
    timestamp = current_timestamp()
    with get_connection() as conn:
        if user_id is not None:
            project = conn.execute("SELECT id FROM projects WHERE id = ? AND user_id = ?", (project_id, user_id)).fetchone()
            if not project:
                raise ValueError("Proyek tidak ditemukan atau bukan milik akun ini.")
        cursor = conn.execute("INSERT INTO project_memory (project_id, memory_type, content, importance, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?)", (project_id, memory_type, content.strip(), importance, timestamp, timestamp))
        memory_id = cursor.lastrowid
    return memory_id

def get_project_memories(project_id, limit=50, user_id=None):
    limit = normalize_limit(limit)
    with get_connection() as conn:
        if user_id is not None:
            project = conn.execute("SELECT id FROM projects WHERE id = ? AND user_id = ?", (project_id, user_id)).fetchone()
            if not project:
                return []
        rows = conn.execute("SELECT * FROM project_memory WHERE project_id = ? ORDER BY importance DESC, updated_at DESC LIMIT ?", (project_id, limit)).fetchall()
    return [dict(row) for row in rows]

def add_knowledge_document(title, content, source="", metadata=None):
    if not title or not str(title).strip():
        raise ValueError("Judul dokumen wajib diisi.")
    if not isinstance(content, str) or not content.strip():
        raise ValueError("Isi dokumen tidak boleh kosong.")
    timestamp = current_timestamp()
    if metadata is None:
        metadata = {}
    with get_connection() as conn:
        cursor = conn.execute("INSERT INTO knowledge_documents (title, source, content, metadata_json, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?)", (str(title).strip(), source, content, encode_json(metadata), timestamp, timestamp))
        document_id = cursor.lastrowid
    return document_id

def search_knowledge_documents(keyword, limit=10):
    limit = normalize_limit(limit, default=10, maximum=200)
    keyword = str(keyword or "").strip()
    if not keyword:
        return []
    search_term = f"%{keyword}%"
    with get_connection() as conn:
        rows = conn.execute("SELECT * FROM knowledge_documents WHERE title LIKE ? OR content LIKE ? ORDER BY updated_at DESC LIMIT ?", (search_term, search_term, limit)).fetchall()
    documents = []
    for row in rows:
        document = dict(row)
        document["metadata"] = decode_json(document.pop("metadata_json"), {})
        documents.append(document)
    return documents

def get_knowledge_document(document_id):
    with get_connection() as conn:
        row = conn.execute("SELECT * FROM knowledge_documents WHERE id = ?", (document_id,)).fetchone()
    if not row:
        return None
    document = dict(row)
    document["metadata"] = decode_json(document.pop("metadata_json"), {})
    return document

def delete_knowledge_document(document_id):
    with get_connection() as conn:
        cursor = conn.execute("DELETE FROM knowledge_documents WHERE id = ?", (document_id,))
    return cursor.rowcount > 0

def get_project_context(project_id, user_id=None):
    project = get_project(project_id, user_id=user_id)
    if not project:
        return None
    return {"project": project, "tasks": get_project_tasks(project_id, user_id=user_id), "files": get_project_files(project_id, user_id=user_id), "memories": get_project_memories(project_id, user_id=user_id)}

def database_info():
    with get_connection() as conn:
        tables = conn.execute("SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%' ORDER BY name").fetchall()
        conversation_count = conn.execute("SELECT COUNT(*) AS total FROM conversations").fetchone()["total"]
        message_count = conn.execute("SELECT COUNT(*) AS total FROM messages").fetchone()["total"]
        project_count = conn.execute("SELECT COUNT(*) AS total FROM projects").fetchone()["total"]
    return {"database_path": str(DATABASE_PATH), "tables": [row["name"] for row in tables], "total_conversations": conversation_count, "total_messages": message_count, "total_projects": project_count}

def database_health_check():
    with get_connection() as conn:
        result = conn.execute("PRAGMA integrity_check").fetchone()
        foreign_keys = conn.execute("PRAGMA foreign_key_check").fetchall()
    return {"database": str(DATABASE_PATH), "integrity": result[0] if result else "unknown", "foreign_key_errors": len(foreign_keys), "healthy": (result is not None and result[0] == "ok" and len(foreign_keys) == 0)}

if __name__ == "__main__":
    print("\n")
    print("=" * 55)
    print("APRIL GPT DATABASE MANAGER")
    print("=" * 55)
    try:
        init_db()
        information = database_info()
        health = database_health_check()
        print("\nDATABASE INFORMATION")
        print("DATABASE:", information["database_path"])
        print("TOTAL CONVERSATIONS:", information["total_conversations"])
        print("TOTAL MESSAGES:", information["total_messages"])
        print("TOTAL PROJECTS:", information["total_projects"])
        print("\nAVAILABLE TABLES")
        for table in information["tables"]:
            print("-", table)
        print("\nDATABASE HEALTH")
        print("INTEGRITY:", health["integrity"])
        print("FOREIGN KEY ERRORS:", health["foreign_key_errors"])
        print("STATUS:", "HEALTHY" if health["healthy"] else "CHECK REQUIRED")
        print("\nDATABASE INITIALIZATION SUCCESSFUL - Powered by. MR ONE")
    except Exception as error:
        print("\nDATABASE INITIALIZATION FAILED")
        print("ERROR:", error)
    print("=" * 55)
