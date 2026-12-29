import httpx
from app.database.connection import SessionLocal
from app.models.user import User
from app.core.security import create_access_token

c = httpx.Client(base_url="http://127.0.0.1:8000", follow_redirects=True)
db = SessionLocal()
u = db.query(User).filter(User.email == "masi@gmail.com").first()
token = create_access_token(u.id)
headers = {"Authorization": f"Bearer {token}"}

docs = c.get("/api/documents", headers=headers).json().get("data", [])
print(f"Total documents for {u.email}: {len(docs)}")
sura_doc = next((d for d in docs if "સૂરા" in d.get("name", "")), docs[0] if docs else None)
print(f"Target document: {sura_doc.get('name')} (ID: {sura_doc.get('id')})")

# Test 1: 'hi'
print("\n" + "="*50)
print("TEST 1: User says 'hi'")
print("="*50)
res1 = c.post("/api/chat/ask", json={"question": "hi", "document_id": sura_doc["id"] if sura_doc else None}, headers=headers, timeout=60)
data1 = res1.json().get("data", {})
print("HTTP Status:", res1.status_code)
print("AI Response:\n" + str(data1.get("text")))
print("\nAnswer Status:", data1.get("answer_status", "answered"))
print("Claims:", len(data1.get("claims", [])))

# Test 2: 'What are the main objectives mentioned in the uploaded document?'
print("\n" + "="*50)
print("TEST 2: User asks 'What are the main objectives mentioned in the uploaded document?'")
print("="*50)
res2 = c.post(
    "/api/chat/ask",
    json={"question": "What are the main objectives mentioned in the uploaded document?", "document_id": sura_doc["id"] if sura_doc else None},
    headers=headers,
    timeout=60
)
data2 = res2.json().get("data", {})
print("HTTP Status:", res2.status_code)
print("AI Response:\n" + str(data2.get("text")))
print("\nEvidence / Citations count:", len(data2.get("evidenceList", [])))
for ev in data2.get("evidenceList", [])[:3]:
    print(f" - [{ev.get('citationNumber')}] {ev.get('documentName')} Page {ev.get('pageNumber')}: {ev.get('passage', '')[:100]}...")

db.close()
