DROP TABLE IF EXISTS user_devices CASCADE;
DROP TABLE IF EXISTS user_subscriptions CASCADE;
DROP TABLE IF EXISTS notices CASCADE;
DROP TABLE IF EXISTS profiles CASCADE;
DROP TABLE IF EXISTS notice_categories CASCADE;


-- 1. 카테고리 테이블 (notice_categories)
CREATE TABLE notice_categories (
    id SERIAL PRIMARY KEY,
    name TEXT
);


INSERT INTO notice_categories (id, name) VALUES
    (1, '학사'), (2, '장학'), (3, '취업'), (4, '일반'), (5, '행사');


-- 2. 유저 프로필 테이블 (profiles)
-- 명세서: Supabase Auth와 연동, PK/UUID
CREATE TABLE profiles (
    id UUID PRIMARY KEY REFERENCES auth.users(id),
    email TEXT,
    nickname TEXT,
    department TEXT,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT timezone('utc'::text, now())
);


-- 3. 공지사항 테이블 (notices)
CREATE TABLE notices (
    id SERIAL PRIMARY KEY,
    category_id INTEGER REFERENCES notice_categories(id),
    title TEXT,
    content TEXT,
    raw_content TEXT,
    origin_url TEXT UNIQUE,
    author TEXT,
    published_date DATE,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT timezone('utc'::text, now())
);


-- 4. 유저 구독 테이블 (user_subscriptions)
-- 명세서: user_id, category_id 만 존재, 복합키 설정
CREATE TABLE user_subscriptions (
    user_id UUID REFERENCES profiles(id),
    category_id INTEGER REFERENCES notice_categories(id),
    PRIMARY KEY (user_id, category_id) -- 두 컬럼을 묶어 복합키로 설정하여 중복 방지
);


-- 5. 푸시 토큰 테이블 (user_devices)
CREATE TABLE user_devices (
    user_id UUID REFERENCES profiles(id),
    expo_push_token TEXT UNIQUE,
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT timezone('utc'::text, now())
);