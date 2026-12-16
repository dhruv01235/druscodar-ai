-- Postgres production schema (SQLite dev fallback mirrors this)
CREATE TABLE users(id SERIAL PRIMARY KEY,email TEXT UNIQUE NOT NULL,password_hash TEXT NOT NULL,plan TEXT DEFAULT 'free',is_admin BOOLEAN DEFAULT FALSE,totp_secret TEXT,created_at TIMESTAMPTZ DEFAULT now());
CREATE TABLE sessions(token_hash TEXT PRIMARY KEY,user_id INT REFERENCES users(id),expires_at DOUBLE PRECISION);
CREATE TABLE rate_limits(key TEXT PRIMARY KEY,count INT,window_start DOUBLE PRECISION);
CREATE TABLE audit_log(id SERIAL PRIMARY KEY,user_id INT,action TEXT,detail TEXT,created_at TIMESTAMPTZ DEFAULT now());
CREATE TABLE agent_runs(id SERIAL PRIMARY KEY,user_id INT,prompt TEXT,status TEXT,steps JSONB,result JSONB,created_at TIMESTAMPTZ DEFAULT now());
CREATE TABLE patches(id SERIAL PRIMARY KEY,user_id INT,path TEXT,diff TEXT,new_content TEXT,status TEXT DEFAULT 'pending',checkpoint TEXT,created_at TIMESTAMPTZ DEFAULT now());
CREATE TABLE commands(id SERIAL PRIMARY KEY,user_id INT,command TEXT,status TEXT,output TEXT,created_at TIMESTAMPTZ DEFAULT now());
CREATE TABLE subscriptions(id SERIAL PRIMARY KEY,user_id INT,plan TEXT,status TEXT,provider TEXT,provider_ref TEXT,created_at TIMESTAMPTZ DEFAULT now());
