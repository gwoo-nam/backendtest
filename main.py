import os
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, EmailStr
from supabase import create_client, Client
from dotenv import load_dotenv
from typing import List, Optional
from datetime import date

# 1. 환경변수(.env) 불러오기 및 Supabase 연결
load_dotenv()
SUPABASE_URL = os.getenv("SUPABASE_URL")
SUPABASE_KEY = os.getenv("SUPABASE_KEY")

supabase: Client = create_client(SUPABASE_URL, SUPABASE_KEY)

# 2. FastAPI 앱 초기화
app = FastAPI(
    title="서강대 공지사항 알리미 API",
    description="크롤링 데이터 적재 및 앱 클라이언트 제공용 API",
    version="1.0.0"
)

# ==========================================
# Pydantic 모델 (요청/응답 데이터 구조 검증용 Schema)
# ==========================================
class EmailVerifyRequest(BaseModel):
    email: EmailStr

class NoticeCreate(BaseModel):
    category_id: int
    title: str
    content: str
    raw_content: str
    origin_url: str
    author: str
    published_date: date

class NoticeSyncRequest(BaseModel):
    notices: List[NoticeCreate]

# ==========================================
# API 엔드포인트 구현
# ==========================================

# [체크리스트 1] Health Check API
@app.get("/health", tags=["System"])
def health_check():
    """서버가 정상적으로 켜져 있는지 확인합니다."""
    return {"status": "ok", "message": "FastAPI Server is running successfully."}

# [체크리스트 4] 서강대 도메인 검증 로직
@app.post("/auth/verify-email", tags=["Auth"])
def verify_sogang_email(request: EmailVerifyRequest):
    """회원가입 전 이메일이 @sogang.ac.kr로 끝나는지 검증합니다."""
    if not request.email.endswith("@sogang.ac.kr"):
        # 서강대 이메일이 아니면 400 에러를 던집니다.
        raise HTTPException(status_code=400, detail="서강대학교 도메인(@sogang.ac.kr) 이메일만 가입 가능합니다.")
    
    return {"is_valid": True, "message": "서강대학교 이메일이 확인되었습니다."}

# [액션 아이템 3] 공지사항 조회 API
@app.get("/notices", tags=["Notices"])
def get_notices(category_id: Optional[int] = None, limit: int = 20):
    """DB에서 공지사항을 최신순으로 가져옵니다. 카테고리 필터링이 가능합니다."""
    query = supabase.table("notices").select("*").order("published_date", desc=True).limit(limit)
    
    # 프론트에서 특정 카테고리를 눌렀을 경우 필터 추가
    if category_id:
        query = query.eq("category_id", category_id)
        
    response = query.execute()
    return response.data

# [액션 아이템 5, 6] 데이터 적재 및 중복 체크 방어 API
@app.post("/notices/sync", tags=["Notices"])
def sync_notices(request: NoticeSyncRequest):
    """크롤링 팀에서 보내준 데이터를 DB에 적재합니다. 중복(origin_url)은 무시됩니다."""
    inserted_count = 0
    skipped_count = 0

    for notice in request.notices:
        try:
            # DB에 데이터 삽입 시도 (origin_url이 UNIQUE이므로 중복시 에러 발생)
            data = notice.model_dump() # Pydantic 모델을 딕셔너리로 변환
            data['published_date'] = data['published_date'].isoformat() # 날짜를 문자열로 변환
            
            supabase.table("notices").insert(data).execute()
            inserted_count += 1
            
            # TODO: 여기에 "새 공지가 들어왔으니 구독자에게 Expo Push 날리는 로직"이 추가되어야 합니다.
            
        except Exception as e:
            # 에러 메시지에 'duplicate key value' 등이 포함되면 중복으로 간주하고 스킵
            skipped_count += 1
            print(f"Skip: {notice.title} (Reason: {str(e)})")

    return {
        "message": "Sync completed",
        "inserted_count": inserted_count,
        "skipped_count": skipped_count
    }