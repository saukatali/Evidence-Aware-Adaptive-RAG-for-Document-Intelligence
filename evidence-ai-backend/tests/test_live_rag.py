import httpx

client = httpx.Client(base_url="http://127.0.0.1:8000", follow_redirects=True)

# 1. Login
res = client.post("/api/auth/login", json={"email": "john.doe@example.com", "password": "password123"})
print("Login status:", res.status_code)
login_data = res.json()
token = login_data.get("access_token") or login_data.get("token")
headers = {"Authorization": f"Bearer {token}"}

# 2. Get Documents
res_docs = client.get("/api/documents", headers=headers)
docs_data = res_docs.json()
if isinstance(docs_data, dict):
    docs = docs_data.get("data") if isinstance(docs_data.get("data"), list) else docs_data.get("documents", [])
else:
    docs = docs_data
print(f"User documents found: {len(docs)}")
for d in docs[:3]:
    print(f" - {d.get('filename')} ({d.get('status')}) - {d.get('chunk_count')} chunks")

# 3. Create Chat Session and Ask Question
res_sess = client.post("/api/chat/sessions", json={"title": "Live Verification Chat"}, headers=headers)
sess_data = res_sess.json()
session_id = sess_data.get("data", {}).get("id") or sess_data.get("id")
print(f"Created chat session: {session_id}")

ask_payload = {
    "conversation_id": session_id,
    "question": "What is the primary objective of this architecture and how does evidence verification work?",
    "document_id": "doc-1"
}
res_ask = client.post("/api/chat/ask", json=ask_payload, headers=headers, timeout=60)
print(f"Ask response code: {res_ask.status_code}")
ask_json = res_ask.json()
data = ask_json.get("data", {}).get("message", ask_json.get("data", {}))
print("\n--- Answer Text ---")
print(data.get("content") or data.get("text"))
print(f"\nFaithfulness score: {data.get('faithfulness')}")
print(f"Total claims: {len(data.get('claims', []))}")
for claim in data.get("claims", [])[:3]:
    print(f"  * Claim: {claim.get('text')} [Status: {claim.get('status')}]")
print(f"Total citations: {len(data.get('citations', []))}")
for cit in data.get("citations", [])[:3]:
    print(f"  * Citation [{cit.get('id')}]: {cit.get('document_name')} - Page/Sheet: {cit.get('page_number')}")

print("\n--- Answer Text ---")
print(data.get("text"))
print(f"\nFaithfulness score: {data.get('faithfulness')}")
print(f"Total claims: {len(data.get('claims', []))}")
for claim in data.get("claims", [])[:3]:
    print(f"  * Claim: {claim.get('text')} [Status: {claim.get('status')}]")
print(f"Total citations: {len(data.get('citations', []))}")
for cit in data.get("citations", [])[:3]:
    print(f"  * Citation [{cit.get('id')}]: {cit.get('document_name')} - Page/Sheet: {cit.get('page_number')}")
