-- SellerResolve PostgreSQL Database & Role Bootstrap Script
-- Run this in pgAdmin 4 Query Tool while connected to the default 'postgres' database
-- as a superuser (e.g., 'postgres').
--
-- IMPORTANT: Replace 'replace-with-your-own-password' below with the exact password
-- configured for POSTGRES_PASSWORD / DATABASE_URL in your local .env and apps/api/.env files.

DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'sellerresolve') THEN
        CREATE ROLE sellerresolve WITH LOGIN PASSWORD 'Woben';
    ELSE
        ALTER ROLE sellerresolve WITH LOGIN PASSWORD 'Woben';
    END IF;
END
$$;

-- Note: PostgreSQL does not allow CREATE DATABASE inside a transaction block.
-- In pgAdmin 4 Query Tool, running multiple statements at once wraps them in an
-- implicit transaction and throws SQL state 25001.
-- Highlight ONLY lines 23-26 below (just the single CREATE DATABASE statement) and click Execute,
-- OR use pgAdmin 4 UI: Right-click Databases -> Create -> Database (Name: sellerresolve, Owner: sellerresolve).
CREATE DATABASE sellerresolve
    WITH OWNER = sellerresolve
    ENCODING = 'UTF8'
    TEMPLATE = template0;

-- Optional (run separately after CREATE DATABASE succeeds; OWNER already has full database privileges):
GRANT ALL PRIVILEGES ON DATABASE sellerresolve TO sellerresolve;

