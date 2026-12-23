-- =====================================================================
-- db/support_schema.sql - Etape 5 : tables du support client (tickets)
-- Rejouable : CREATE ... IF NOT EXISTS ne touche pas aux tickets existants.
-- Pas de cle etrangere vers les tables Olist : elles sont recreees a chaque
-- rechargement (scripts/load_olist.py). Le code verifie les commandes lui-meme.
-- =====================================================================

CREATE TABLE IF NOT EXISTS tickets (
    ticket_id          BIGSERIAL PRIMARY KEY,
    customer_unique_id TEXT NOT NULL,
    order_id           TEXT,
    category           TEXT NOT NULL,
    description        TEXT NOT NULL,
    status             TEXT NOT NULL DEFAULT 'open'
        CHECK (status IN ('open', 'waiting_advisor', 'in_progress', 'resolved', 'closed')),
    priority           TEXT NOT NULL DEFAULT 'normal'
        CHECK (priority IN ('low', 'normal', 'high')),
    escalated          BOOLEAN NOT NULL DEFAULT FALSE,
    escalation_reason  TEXT,
    refund_status      TEXT NOT NULL DEFAULT 'none'
        CHECK (refund_status IN ('none', 'requested', 'approved_simulated', 'rejected')),
    refund_amount      NUMERIC(12, 2),
    created_at         TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at         TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS idx_tickets_customer ON tickets (customer_unique_id);
CREATE INDEX IF NOT EXISTS idx_tickets_status ON tickets (status);

CREATE TABLE IF NOT EXISTS ticket_events (
    event_id   BIGSERIAL PRIMARY KEY,
    ticket_id  BIGINT NOT NULL REFERENCES tickets (ticket_id) ON DELETE CASCADE,
    author     TEXT NOT NULL CHECK (author IN ('customer', 'agent', 'advisor', 'system')),
    event_type TEXT NOT NULL,
    message    TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS idx_ticket_events_ticket ON ticket_events (ticket_id);

-- Etape 7 : avis des clients sur les reponses du robot (pouce en haut / en bas).
-- source = qui a ecrit la reponse : trained (notre modele), llm (Qwen) ou template.
CREATE TABLE IF NOT EXISTS message_feedback (
    feedback_id        BIGSERIAL PRIMARY KEY,
    customer_unique_id TEXT NOT NULL,
    conversation_id    TEXT,
    source             TEXT NOT NULL CHECK (source IN ('trained', 'llm', 'template')),
    agent              TEXT,
    intent             TEXT,
    helpful            BOOLEAN NOT NULL,
    question           TEXT,
    reply              TEXT NOT NULL,
    created_at         TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS idx_feedback_source ON message_feedback (source);
