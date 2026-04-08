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

# --- 회원가입 및 유저 관리용 신규 모델 ---
class SendCodeRequest(BaseModel):
    email: EmailStr

class VerifyCodeRequest(BaseModel):
    email: EmailStr
    code: str

class ProfileUpdateRequest(BaseModel):
    user_id: str  
    nickname: str
    department: str

class SubscriptionUpdateRequest(BaseModel):
    user_id: str
    category_ids: List[int] 


# ==========================================
# API 엔드포인트 구현
# ==========================================

# ----------------- System -----------------
@app.get("/health", tags=["System"])
def health_check():
    """서버가 정상적으로 켜져 있는지 확인합니다."""
    return {"status": "ok", "message": "FastAPI Server is running successfully."}


# ----------------- Auth -----------------
@app.post("/auth/send-code", tags=["Auth"])
def send_verification_code(request: SendCodeRequest):
    """[프론트 2단계-1] 서강대 이메일 확인 후, 인증번호(OTP)를 발송합니다."""
    if not request.email.endswith("@sogang.ac.kr"):
        raise HTTPException(status_code=400, detail="서강대학교 도메인(@sogang.ac.kr) 이메일만 가입 가능합니다.")
    
    try:
        # Supabase를 통해 해당 이메일로 6자리 OTP 발송
        supabase.auth.sign_in_with_otp({"email": request.email})
        return {"message": "인증번호가 이메일로 발송되었습니다."}
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"이메일 발송 실패: {str(e)}")

@app.post("/auth/verify-code", tags=["Auth"])
def verify_code(request: VerifyCodeRequest):
    """[프론트 2단계-2] 사용자가 입력한 인증번호를 확인하고 가입 처리를 합니다."""
    try:
        # Supabase에 인증번호 확인 요청
        res = supabase.auth.verify_otp(
            {"email": request.email, "token": request.code, "type": "email"}
        )
        
        user_id = res.user.id
        
        # profiles 테이블에 유저가 없다면 빈 껍데기 생성 (있다면 무시)
        supabase.table("profiles").upsert({
            "id": user_id,
            "email": request.email
        }).execute()

        return {
            "message": "인증이 완료되었습니다.",
            "user_id": user_id,
            "access_token": res.session.access_token
        }
    except Exception as e:
        raise HTTPException(status_code=400, detail="인증번호가 일치하지 않거나 만료되었습니다.")


# ----------------- User -----------------
@app.put("/users/me/profile", tags=["User"])
def update_profile(request: ProfileUpdateRequest):
    """[프론트 3단계] 닉네임과 학과 정보를 저장하거나 수정합니다."""
    try:
        response = supabase.table("profiles").update({
            "nickname": request.nickname,
            "department": request.department
        }).eq("id", request.user_id).execute()
        
        return {"message": "프로필이 성공적으로 저장되었습니다.", "data": response.data}
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"프로필 저장 실패: {str(e)}")

@app.put("/users/me/subscriptions", tags=["User"])
def update_subscriptions(request: SubscriptionUpdateRequest):
    """[프론트 4단계] 사용자가 선택한 구독 카테고리를 저장하거나 수정합니다."""
    try:
        # 1. 기존 구독 내역 삭제 (초기화)
        supabase.table("user_subscriptions").delete().eq("user_id", request.user_id).execute()
        
        # 2. 새로 넘어온 카테고리 목록 삽입
        if request.category_ids:
            insert_data = [
                {"user_id": request.user_id, "category_id": cat_id} 
                for cat_id in request.category_ids
            ]
            supabase.table("user_subscriptions").insert(insert_data).execute()
            
        return {"message": "구독 설정이 성공적으로 저장되었습니다."}
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"구독 설정 저장 실패: {str(e)}")


# ----------------- Notices -----------------
@app.get("/notices", tags=["Notices"])
def get_notices(category_id: Optional[int] = None, limit: int = 20):
    """DB에서 공지사항을 최신순으로 가져옵니다. 카테고리 필터링이 가능합니다."""
    query = supabase.table("notices").select("*").order("published_date", desc=True).limit(limit)
    
    if category_id:
        query = query.eq("category_id", category_id)
        
    response = query.execute()
    return response.data

@app.post("/notices/sync", tags=["Notices"])
def sync_notices(request: NoticeSyncRequest):
    """크롤링 팀에서 보내준 데이터를 DB에 적재합니다. 중복(origin_url)은 무시됩니다."""
    inserted_count = 0
    skipped_count = 0

    for notice in request.notices:
        try:
            data = notice.model_dump() 
            data['published_date'] = data['published_date'].isoformat() 
            
            supabase.table("notices").insert(data).execute()
            inserted_count += 1
            
            # TODO: 구독자에게 Expo Push 날리는 로직 추가
            
        except Exception as e:
            skipped_count += 1
            print(f"Skip: {notice.title} (Reason: {str(e)})")

    return {
        "message": "Sync completed",
        "inserted_count": inserted_count,
        "skipped_count": skipped_count
    }