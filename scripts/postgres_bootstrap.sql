-- SellerResolve PostgreSQL Database & Role Bootstrap Script
-- Run this in pgAdmin 4 Query Tool while connected to the default 'postgres' database
-- as a superuser (e.g., 'postgres').
--
-- IMPORTANT: Replace 'replace-with-your-own-password' below with the exact password
-- configured for POSTGRES_PASSWORD / DATABASE_URL in your local .env and apps/api/.env files.

DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'sellerresolve') THEN
        CREATE ROLE sellerresolve WITH LOGIN PASSWORD 'replace-with-your-own-password';
    ELSE
        ALTER ROLE sellerresolve WITH LOGIN PASSWORD 'replace-with-your-own-password';
    END IF;
END
$$;

-- Note: PostgreSQL does not allow CREATE DATABASE inside a DO block or transaction.
-- Highlight and execute the statement below separately in pgAdmin 4 (or use right-click -> Create -> Database):
CREATE DATABASE sellerresolve
    WITH OWNER = sellerresolve
    ENCODING = 'UTF8'
    TEMPLATE = template0;

GRANT ALL PRIVILEGES ON DATABASE sellerresolve TO sellerresolve;
