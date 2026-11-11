-- SellerResolve PostgreSQL Schema DDL
-- Generated from existing SQLAlchemy models & Alembic head: d4a9e2c7f1b5
-- Run this in pgAdmin 4 Query Tool while connected to the 'sellerresolve' database.

BEGIN;

CREATE TABLE audit_logs (
	seller_id VARCHAR(36), 
	chain_key VARCHAR(36) NOT NULL, 
	sequence INTEGER NOT NULL, 
	case_id VARCHAR(36), 
	actor_id VARCHAR(36), 
	actor_role VARCHAR(32) NOT NULL, 
	action VARCHAR(128) NOT NULL, 
	payload JSONB NOT NULL, 
	prev_hash VARCHAR(64) NOT NULL, 
	current_hash VARCHAR(64) NOT NULL, 
	hash_version INTEGER NOT NULL, 
	timestamp TIMESTAMP WITH TIME ZONE NOT NULL, 
	id VARCHAR(36) NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	PRIMARY KEY (id), 
	CONSTRAINT uq_audit_logs_chain_sequence UNIQUE (chain_key, sequence)
);

CREATE INDEX ix_audit_logs_id ON audit_logs (id);

CREATE INDEX ix_audit_logs_actor_id ON audit_logs (actor_id);

CREATE INDEX ix_audit_logs_action ON audit_logs (action);

CREATE INDEX ix_audit_logs_chain_key ON audit_logs (chain_key);

CREATE INDEX ix_audit_logs_case_id ON audit_logs (case_id);

CREATE INDEX ix_audit_logs_current_hash ON audit_logs (current_hash);

CREATE INDEX ix_audit_logs_seller_id ON audit_logs (seller_id);

CREATE INDEX ix_audit_logs_timestamp ON audit_logs (timestamp);

CREATE TABLE audit_chain_state (
	chain_key VARCHAR(36) NOT NULL, 
	last_hash VARCHAR(64) NOT NULL, 
	last_sequence INTEGER NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	id VARCHAR(36) NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	PRIMARY KEY (id)
);

CREATE INDEX ix_audit_chain_state_id ON audit_chain_state (id);

CREATE UNIQUE INDEX ix_audit_chain_state_chain_key ON audit_chain_state (chain_key);

CREATE TABLE users (
	email VARCHAR(255) NOT NULL, 
	password_hash VARCHAR(255) NOT NULL, 
	role VARCHAR(32) NOT NULL, 
	full_name VARCHAR(255) NOT NULL, 
	phone VARCHAR(64), 
	is_active BOOLEAN NOT NULL, 
	id VARCHAR(36) NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	PRIMARY KEY (id)
);

CREATE INDEX ix_users_id ON users (id);

CREATE UNIQUE INDEX ix_users_email ON users (email);

CREATE INDEX ix_users_role ON users (role);

CREATE TABLE buyers (
	user_id VARCHAR(36) NOT NULL, 
	phone VARCHAR(64), 
	default_shipping_address JSONB, 
	id VARCHAR(36) NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(user_id) REFERENCES users (id) ON DELETE CASCADE
);

CREATE UNIQUE INDEX ix_buyers_user_id ON buyers (user_id);

CREATE INDEX ix_buyers_id ON buyers (id);

CREATE TABLE sellers (
	user_id VARCHAR(36) NOT NULL, 
	store_name VARCHAR(255) NOT NULL, 
	store_url VARCHAR(512), 
	currency VARCHAR(3) NOT NULL, 
	status VARCHAR(32) NOT NULL, 
	onboarding_step INTEGER NOT NULL, 
	id VARCHAR(36) NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(user_id) REFERENCES users (id) ON DELETE CASCADE
);

CREATE INDEX ix_sellers_id ON sellers (id);

CREATE UNIQUE INDEX ix_sellers_user_id ON sellers (user_id);

CREATE INDEX ix_sellers_status ON sellers (status);

CREATE TABLE sessions (
	user_id VARCHAR(36) NOT NULL, 
	token_hash VARCHAR(64) NOT NULL, 
	last_seen_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	expires_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	revoked_at TIMESTAMP WITH TIME ZONE, 
	user_agent VARCHAR(512), 
	ip VARCHAR(64), 
	id VARCHAR(36) NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(user_id) REFERENCES users (id) ON DELETE CASCADE
);

CREATE INDEX ix_sessions_user_id ON sessions (user_id);

CREATE INDEX ix_sessions_revoked_at ON sessions (revoked_at);

CREATE INDEX ix_sessions_id ON sessions (id);

CREATE INDEX ix_sessions_expires_at ON sessions (expires_at);

CREATE INDEX ix_sessions_user_id_revoked_at ON sessions (user_id, revoked_at);

CREATE UNIQUE INDEX ix_sessions_token_hash ON sessions (token_hash);

CREATE TABLE orders (
	seller_id VARCHAR(36) NOT NULL, 
	buyer_id VARCHAR(36), 
	order_number VARCHAR(128) NOT NULL, 
	customer_email VARCHAR(255), 
	order_date TIMESTAMP WITH TIME ZONE NOT NULL, 
	currency VARCHAR(3) NOT NULL, 
	total_amount INTEGER NOT NULL, 
	payment_method VARCHAR(32) NOT NULL, 
	payment_status VARCHAR(32) NOT NULL, 
	order_status VARCHAR(32) NOT NULL, 
	shipping_address JSONB NOT NULL, 
	items JSONB NOT NULL, 
	id VARCHAR(36) NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	PRIMARY KEY (id), 
	CONSTRAINT uq_orders_seller_order_number UNIQUE (seller_id, order_number), 
	CONSTRAINT uq_orders_id_seller_id UNIQUE (id, seller_id), 
	FOREIGN KEY(seller_id) REFERENCES sellers (id) ON DELETE CASCADE, 
	FOREIGN KEY(buyer_id) REFERENCES buyers (id) ON DELETE SET NULL
);

CREATE INDEX ix_orders_buyer_id ON orders (buyer_id);

CREATE INDEX ix_orders_customer_email ON orders (customer_email);

CREATE INDEX ix_orders_order_number ON orders (order_number);

CREATE INDEX ix_orders_payment_status ON orders (payment_status);

CREATE INDEX ix_orders_id ON orders (id);

CREATE INDEX ix_orders_seller_id ON orders (seller_id);

CREATE INDEX ix_orders_order_status ON orders (order_status);

CREATE TABLE seller_operations (
	seller_id VARCHAR(36) NOT NULL, 
	warehouse_pincodes JSONB NOT NULL, 
	serviceable_pincodes JSONB NOT NULL, 
	courier_partners JSONB NOT NULL, 
	cod_enabled BOOLEAN NOT NULL, 
	support_email VARCHAR(255), 
	support_phone VARCHAR(64), 
	business_hours JSONB, 
	id VARCHAR(36) NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(seller_id) REFERENCES sellers (id) ON DELETE CASCADE
);

CREATE INDEX ix_seller_operations_id ON seller_operations (id);

CREATE UNIQUE INDEX ix_seller_operations_seller_id ON seller_operations (seller_id);

CREATE TABLE seller_policies (
	seller_id VARCHAR(36) NOT NULL, 
	version INTEGER NOT NULL, 
	is_active BOOLEAN NOT NULL, 
	policy_yaml TEXT NOT NULL, 
	parsed_rules JSONB NOT NULL, 
	currency VARCHAR(3) DEFAULT 'INR' NOT NULL, 
	content_sha256 VARCHAR(64), 
	source VARCHAR(16), 
	published_by_user_id VARCHAR(36), 
	activated_at TIMESTAMP WITH TIME ZONE, 
	id VARCHAR(36) NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	PRIMARY KEY (id), 
	CONSTRAINT uq_seller_policies_seller_version UNIQUE (seller_id, version), 
	FOREIGN KEY(seller_id) REFERENCES sellers (id) ON DELETE CASCADE, 
	FOREIGN KEY(published_by_user_id) REFERENCES users (id) ON DELETE SET NULL
);

CREATE INDEX ix_seller_policies_id ON seller_policies (id);

CREATE UNIQUE INDEX uq_seller_policies_one_active ON seller_policies (seller_id) WHERE is_active;

CREATE INDEX ix_seller_policies_seller_id ON seller_policies (seller_id);

CREATE INDEX ix_seller_policies_published_by_user_id ON seller_policies (published_by_user_id);

CREATE INDEX ix_seller_policies_seller_active ON seller_policies (seller_id, is_active);

CREATE TABLE seller_customer_links (
	seller_id VARCHAR(36) NOT NULL, 
	buyer_id VARCHAR(36), 
	invite_token_hash VARCHAR(64), 
	invite_status VARCHAR(32) NOT NULL, 
	expires_at TIMESTAMP WITH TIME ZONE, 
	accepted_at TIMESTAMP WITH TIME ZONE, 
	revoked_at TIMESTAMP WITH TIME ZONE, 
	id VARCHAR(36) NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(seller_id) REFERENCES sellers (id) ON DELETE CASCADE, 
	FOREIGN KEY(buyer_id) REFERENCES buyers (id) ON DELETE CASCADE
);

CREATE INDEX ix_seller_customer_links_buyer_id ON seller_customer_links (buyer_id);

CREATE INDEX ix_seller_customer_links_id ON seller_customer_links (id);

CREATE INDEX ix_seller_customer_links_seller_id ON seller_customer_links (seller_id);

CREATE INDEX ix_seller_customer_links_invite_status ON seller_customer_links (invite_status);

CREATE UNIQUE INDEX ix_seller_customer_links_invite_token_hash ON seller_customer_links (invite_token_hash);

CREATE TABLE cases (
	seller_id VARCHAR(36) NOT NULL, 
	buyer_id VARCHAR(36) NOT NULL, 
	order_id VARCHAR(36) NOT NULL, 
	case_number VARCHAR(64) NOT NULL, 
	status VARCHAR(32) NOT NULL, 
	issue_category VARCHAR(64) NOT NULL, 
	customer_narrative TEXT NOT NULL, 
	evidence_urls JSONB NOT NULL, 
	decision VARCHAR(32), 
	outcome_details JSONB, 
	resolution_type VARCHAR(32), 
	approved_by VARCHAR(36), 
	resolved_at TIMESTAMP WITH TIME ZONE, 
	id VARCHAR(36) NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	PRIMARY KEY (id), 
	CONSTRAINT fk_cases_seller_order FOREIGN KEY(seller_id, order_id) REFERENCES orders (seller_id, id) ON DELETE CASCADE, 
	FOREIGN KEY(seller_id) REFERENCES sellers (id) ON DELETE CASCADE, 
	FOREIGN KEY(buyer_id) REFERENCES buyers (id) ON DELETE CASCADE, 
	FOREIGN KEY(order_id) REFERENCES orders (id) ON DELETE CASCADE, 
	FOREIGN KEY(approved_by) REFERENCES users (id) ON DELETE SET NULL
);

CREATE INDEX ix_cases_seller_order ON cases (seller_id, order_id);

CREATE INDEX ix_cases_seller_id ON cases (seller_id);

CREATE INDEX ix_cases_id ON cases (id);

CREATE INDEX ix_cases_buyer_id ON cases (buyer_id);

CREATE INDEX ix_cases_order_id ON cases (order_id);

CREATE INDEX ix_cases_status ON cases (status);

CREATE UNIQUE INDEX ix_cases_case_number ON cases (case_number);

CREATE TABLE order_items (
	order_id VARCHAR(36) NOT NULL, 
	sku VARCHAR(128), 
	title VARCHAR(512) NOT NULL, 
	quantity INTEGER NOT NULL, 
	unit_price_minor INTEGER NOT NULL, 
	returnable BOOLEAN NOT NULL, 
	category VARCHAR(64), 
	id VARCHAR(36) NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	PRIMARY KEY (id), 
	CONSTRAINT ck_order_items_quantity_positive CHECK (quantity > 0), 
	CONSTRAINT ck_order_items_unit_price_non_negative CHECK (unit_price_minor >= 0), 
	FOREIGN KEY(order_id) REFERENCES orders (id) ON DELETE CASCADE
);

CREATE INDEX ix_order_items_sku ON order_items (sku);

CREATE INDEX ix_order_items_id ON order_items (id);

CREATE INDEX ix_order_items_order_id ON order_items (order_id);

CREATE TABLE shipments (
	order_id VARCHAR(36) NOT NULL, 
	courier_partner VARCHAR(128) NOT NULL, 
	tracking_number VARCHAR(128) NOT NULL, 
	awb VARCHAR(128), 
	dispatch_pincode VARCHAR(16) NOT NULL, 
	destination_pincode VARCHAR(16) NOT NULL, 
	promised_delivery_date TIMESTAMP WITH TIME ZONE, 
	actual_delivery_date TIMESTAMP WITH TIME ZONE, 
	status VARCHAR(32) NOT NULL, 
	tracking_events JSONB NOT NULL, 
	id VARCHAR(36) NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(order_id) REFERENCES orders (id) ON DELETE CASCADE
);

CREATE INDEX ix_shipments_status ON shipments (status);

CREATE INDEX ix_shipments_id ON shipments (id);

CREATE INDEX ix_shipments_tracking_number ON shipments (tracking_number);

CREATE INDEX ix_shipments_order_id ON shipments (order_id);

CREATE TABLE actions (
	case_id VARCHAR(36), 
	order_id VARCHAR(36), 
	seller_id VARCHAR(36) NOT NULL, 
	action_type VARCHAR(32) NOT NULL, 
	amount_minor INTEGER, 
	currency VARCHAR(3), 
	status VARCHAR(32) NOT NULL, 
	idempotency_key VARCHAR(128) NOT NULL, 
	external_reference VARCHAR(128), 
	request_payload JSONB NOT NULL, 
	response_payload JSONB NOT NULL, 
	initiated_by VARCHAR(64), 
	approval_id VARCHAR(36), 
	failure_reason TEXT, 
	completed_at TIMESTAMP WITH TIME ZONE, 
	id VARCHAR(36) NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	PRIMARY KEY (id), 
	CONSTRAINT uq_actions_seller_idempotency UNIQUE (seller_id, idempotency_key), 
	CONSTRAINT ck_actions_amount_non_negative CHECK (amount_minor IS NULL OR amount_minor >= 0), 
	FOREIGN KEY(case_id) REFERENCES cases (id) ON DELETE SET NULL, 
	FOREIGN KEY(order_id) REFERENCES orders (id) ON DELETE SET NULL, 
	FOREIGN KEY(seller_id) REFERENCES sellers (id) ON DELETE CASCADE
);

CREATE INDEX ix_actions_case_id ON actions (case_id);

CREATE INDEX ix_actions_action_type ON actions (action_type);

CREATE INDEX ix_actions_status ON actions (status);

CREATE INDEX ix_actions_approval_id ON actions (approval_id);

CREATE INDEX ix_actions_order_id ON actions (order_id);

CREATE INDEX ix_actions_id ON actions (id);

CREATE TABLE case_messages (
	case_id VARCHAR(36) NOT NULL, 
	sender_role VARCHAR(32) NOT NULL, 
	message TEXT NOT NULL, 
	tool_calls JSONB, 
	decision_badge VARCHAR(32), 
	id VARCHAR(36) NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(case_id) REFERENCES cases (id) ON DELETE CASCADE
);

CREATE INDEX ix_case_messages_case_id ON case_messages (case_id);

CREATE INDEX ix_case_messages_id ON case_messages (id);

CREATE TABLE file_uploads (
	uploader_id VARCHAR(36) NOT NULL, 
	case_id VARCHAR(36), 
	original_filename VARCHAR(255) NOT NULL, 
	stored_filename VARCHAR(255) NOT NULL, 
	mime_type VARCHAR(128) NOT NULL, 
	file_size_bytes INTEGER NOT NULL, 
	storage_path VARCHAR(512) NOT NULL, 
	id VARCHAR(36) NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(uploader_id) REFERENCES users (id) ON DELETE CASCADE, 
	FOREIGN KEY(case_id) REFERENCES cases (id) ON DELETE SET NULL, 
	UNIQUE (stored_filename)
);

CREATE INDEX ix_file_uploads_case_id ON file_uploads (case_id);

CREATE INDEX ix_file_uploads_uploader_id ON file_uploads (uploader_id);

CREATE INDEX ix_file_uploads_id ON file_uploads (id);

CREATE TABLE policy_evaluations (
	case_id VARCHAR(36), 
	seller_id VARCHAR(36), 
	order_id VARCHAR(36), 
	seller_policy_id VARCHAR(36), 
	policy_version INTEGER NOT NULL, 
	decision VARCHAR(32) NOT NULL, 
	reason_code VARCHAR(64) NOT NULL, 
	explanation TEXT NOT NULL, 
	evaluation_result JSONB NOT NULL, 
	evaluator_version VARCHAR(32) NOT NULL, 
	evaluated_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	id VARCHAR(36) NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(case_id) REFERENCES cases (id) ON DELETE CASCADE, 
	FOREIGN KEY(seller_policy_id) REFERENCES seller_policies (id) ON DELETE SET NULL
);

CREATE INDEX ix_policy_evaluations_order_id ON policy_evaluations (order_id);

CREATE INDEX ix_policy_evaluations_case_evaluated ON policy_evaluations (case_id, evaluated_at);

CREATE INDEX ix_policy_evaluations_seller_id ON policy_evaluations (seller_id);

CREATE INDEX ix_policy_evaluations_seller_policy_id ON policy_evaluations (seller_policy_id);

CREATE INDEX ix_policy_evaluations_decision ON policy_evaluations (decision);

CREATE INDEX ix_policy_evaluations_id ON policy_evaluations (id);

CREATE INDEX ix_policy_evaluations_case_id ON policy_evaluations (case_id);

CREATE TABLE tracking_events (
	shipment_id VARCHAR(36) NOT NULL, 
	event_timestamp TIMESTAMP WITH TIME ZONE NOT NULL, 
	status VARCHAR(32) NOT NULL, 
	location VARCHAR(255), 
	description TEXT, 
	provider_event_id VARCHAR(128), 
	raw_payload JSONB, 
	id VARCHAR(36) NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(shipment_id) REFERENCES shipments (id) ON DELETE CASCADE
);

CREATE INDEX ix_tracking_events_shipment_timestamp ON tracking_events (shipment_id, event_timestamp);

CREATE UNIQUE INDEX uq_tracking_events_shipment_provider_event ON tracking_events (shipment_id, provider_event_id) WHERE provider_event_id IS NOT NULL;

CREATE INDEX ix_tracking_events_id ON tracking_events (id);

CREATE TABLE action_verifications (
	action_id VARCHAR(36) NOT NULL, 
	verification_status VARCHAR(32) NOT NULL, 
	verification_method VARCHAR(64) NOT NULL, 
	provider_reference VARCHAR(128), 
	provider_response JSONB NOT NULL, 
	verification_attempt INTEGER NOT NULL, 
	verified_at TIMESTAMP WITH TIME ZONE, 
	id VARCHAR(36) NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(action_id) REFERENCES actions (id) ON DELETE CASCADE
);

CREATE INDEX ix_action_verifications_id ON action_verifications (id);

CREATE INDEX ix_action_verifications_action_id ON action_verifications (action_id);

CREATE INDEX ix_action_verifications_status ON action_verifications (verification_status);

CREATE TABLE approval_requests (
	case_id VARCHAR(36) NOT NULL, 
	seller_id VARCHAR(36) NOT NULL, 
	policy_evaluation_id VARCHAR(36), 
	action_id VARCHAR(36), 
	reason TEXT NOT NULL, 
	auto_evaluation_summary JSONB NOT NULL, 
	requested_action JSONB NOT NULL, 
	requested_amount_minor INTEGER, 
	currency VARCHAR(3), 
	status VARCHAR(32) NOT NULL, 
	seller_notes TEXT, 
	decision_reason TEXT, 
	approved_by VARCHAR(36), 
	expires_at TIMESTAMP WITH TIME ZONE, 
	decided_at TIMESTAMP WITH TIME ZONE, 
	id VARCHAR(36) NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(case_id) REFERENCES cases (id) ON DELETE CASCADE, 
	FOREIGN KEY(seller_id) REFERENCES sellers (id) ON DELETE CASCADE, 
	FOREIGN KEY(policy_evaluation_id) REFERENCES policy_evaluations (id) ON DELETE SET NULL, 
	FOREIGN KEY(approved_by) REFERENCES users (id) ON DELETE SET NULL
);

CREATE INDEX ix_approval_requests_policy_evaluation_id ON approval_requests (policy_evaluation_id);

CREATE INDEX ix_approval_requests_seller_status ON approval_requests (seller_id, status);

CREATE INDEX ix_approval_requests_seller_id ON approval_requests (seller_id);

CREATE INDEX ix_approval_requests_status ON approval_requests (status);

CREATE INDEX ix_approval_requests_id ON approval_requests (id);

CREATE INDEX ix_approval_requests_case_id ON approval_requests (case_id);

CREATE INDEX ix_approval_requests_action_id ON approval_requests (action_id);


-- Record Alembic migration revision so `alembic current` and `alembic check` match head
CREATE TABLE IF NOT EXISTS alembic_version (
    version_num VARCHAR(32) NOT NULL,
    CONSTRAINT alembic_version_pkc PRIMARY KEY (version_num)
);
DELETE FROM alembic_version;
INSERT INTO alembic_version (version_num) VALUES ('d4a9e2c7f1b5');

COMMIT;
