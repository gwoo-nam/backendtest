import os
import requests  
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, EmailStr
from supabase import create_client, Client
from dotenv import load_dotenv
from typing import List, Optional
from datetime import date
from fastapi.middleware.cors import CORSMiddleware

# 1. 환경변수(.env) 불러오기 및 Supabase 연결
load_dotenv()
SUPABASE_URL = os.getenv("SUPABASE_URL")
SUPABASE_KEY = os.getenv("SUPABASE_KEY")

supabase: Client = create_client(SUPABASE_URL, SUPABASE_KEY)

DISCORD_WEBHOOK_URL = os.getenv("DISCORD_WEBHOOK_URL")

def send_discord_alert(message: str):
    """디스코드 채널로 긴급 에러 알림을 보냅니다."""
    if not DISCORD_WEBHOOK_URL:
        return # URL이 없으면 그냥 스킵
    
    payload = {"content": f"🚨 **[백엔드 에러 발생]**\n{message}"}
    try:
        requests.post(DISCORD_WEBHOOK_URL, json=payload)
    except Exception as e:
        print(f"디스코드 웹훅 발송 실패: {e}")

# 2. FastAPI 앱 초기화
app = FastAPI(
    title="서강대 공지사항 알리미 API",
    description="크롤링 데이터 적재 및 앱 클라이언트 제공용 API",
    version="1.0.0"
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # 모든 주소에서의 접근을 허용합니다 (테스트 시 가장 편함)
    allow_credentials=True,
    allow_methods=["*"],  # GET, POST, PUT 등 모든 방식을 허용합니다
    allow_headers=["*"],  # 모든 헤더를 허용합니다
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


class DeviceTokenRequest(BaseModel):
    user_id: str
    expo_push_token: str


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
        supabase.auth.sign_in_with_otp({"email": request.email})
        return {"message": "인증번호가 이메일로 발송되었습니다."}
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"이메일 발송 실패: {str(e)}")

@app.post("/auth/verify-code", tags=["Auth"])
def verify_code(request: VerifyCodeRequest):
    """[프론트 2단계-2] 사용자가 입력한 인증번호를 확인하고 가입 처리를 합니다."""
    try:
        res = supabase.auth.verify_otp(
            {"email": request.email, "token": request.code, "type": "email"}
        )
        user_id = res.user.id
        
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
        # 👈 [추가] 서버 콘솔에 진짜 에러 원인을 출력하게 만듭니다.
        print(f"🚨 [Verify 에러 진짜 원인]: {str(e)}") 
        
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
        supabase.table("user_subscriptions").delete().eq("user_id", request.user_id).execute()
        
        if request.category_ids:
            insert_data = [
                {"user_id": request.user_id, "category_id": cat_id} 
                for cat_id in request.category_ids
            ]
            supabase.table("user_subscriptions").insert(insert_data).execute()
            
        return {"message": "구독 설정이 성공적으로 저장되었습니다."}
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"구독 설정 저장 실패: {str(e)}")


@app.post("/users/me/device", tags=["User"])
def register_device(request: DeviceTokenRequest):
    """앱 실행 시 Expo Push Token을 DB에 등록합니다."""
    try:
        supabase.table("user_devices").upsert({
            "user_id": request.user_id,
            "expo_push_token": request.expo_push_token,
            "updated_at": "now()"
        }).execute()
        return {"message": "디바이스 토큰이 성공적으로 등록되었습니다."}
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"토큰 등록 실패: {str(e)}")


# ----------------- Notices -----------------
@app.get("/notices", tags=["Notices"])
def get_notices(category_id: Optional[int] = None, limit: int = 20):
    """DB에서 공지사항을 최신순으로 가져옵니다."""
    query = supabase.table("notices").select("*").order("published_date", desc=True).limit(limit)
    
    if category_id:
        query = query.eq("category_id", category_id)
        
    response = query.execute()
    return response.data

@app.post("/notices/sync", tags=["Notices"])
def sync_notices(request: NoticeSyncRequest):
    """데이터 적재 후 구독자에게 알림을 전송합니다."""
    inserted_count = 0
    skipped_count = 0

    for notice in request.notices:
        try:
            # 1. DB 적재
            data = notice.model_dump() 
            data['published_date'] = data['published_date'].isoformat() 
            supabase.table("notices").insert(data).execute()
            inserted_count += 1
            
            # 2. 푸시 알림 발송 로직
            # 해당 카테고리를 구독 중인 유저 ID 조회
            subs = supabase.table("user_subscriptions").select("user_id").eq("category_id", notice.category_id).execute()
            user_ids = [s["user_id"] for s in subs.data]
            
            if user_ids:
                # 유저들의 푸시 토큰 조회
                devices = supabase.table("user_devices").select("expo_push_token").in_("user_id", user_ids).execute()
                tokens = [d["expo_push_token"] for d in devices.data if d.get("expo_push_token")]
                
                if tokens:
                    expo_url = "https://exp.host/--/api/v2/push/send"
                    # Expo 서버는 최대 100개씩 묶어서 보내는 것을 권장하므로 간단하게 구현
                    payload = [
                        {
                            "to": token,
                            "title": f"새로운 공지가 올라왔어요!",
                            "body": notice.title,
                            "data": {"url": notice.origin_url}
                        } for token in tokens
                    ]
                    requests.post(expo_url, json=payload)
            
        except Exception as e:
            skipped_count += 1
            error_msg = f"📌 **대상**: {notice.title}\n❗ **원인**: {str(e)}"
            
            # 👈 여기서 디스코드로 비명을 지릅니다!
            send_discord_alert(error_msg)
            
            print(f"Skip: {notice.title} (Reason: {str(e)})")

    return {
        "message": "Sync completed",
        "inserted_count": inserted_count,
        "skipped_count": skipped_count
    }