-- +goose Up
-- +goose StatementBegin

-- Pre-event knockdown and control histories, reconstructed from ufc_master.
ALTER TABLE fight_features
    ADD COLUMN IF NOT EXISTS "RedKDLandedPer15" DOUBLE PRECISION,
    ADD COLUMN IF NOT EXISTS "BlueKDLandedPer15" DOUBLE PRECISION,
    ADD COLUMN IF NOT EXISTS "RedKDAbsorbedPer15" DOUBLE PRECISION,
    ADD COLUMN IF NOT EXISTS "BlueKDAbsorbedPer15" DOUBLE PRECISION,
    ADD COLUMN IF NOT EXISTS "RedRecentKDLandedPer15" DOUBLE PRECISION,
    ADD COLUMN IF NOT EXISTS "BlueRecentKDLandedPer15" DOUBLE PRECISION,
    ADD COLUMN IF NOT EXISTS "RedRecentKDAbsorbedPer15" DOUBLE PRECISION,
    ADD COLUMN IF NOT EXISTS "BlueRecentKDAbsorbedPer15" DOUBLE PRECISION,
    ADD COLUMN IF NOT EXISTS "RedKDHistoryFights" DOUBLE PRECISION,
    ADD COLUMN IF NOT EXISTS "BlueKDHistoryFights" DOUBLE PRECISION,
    ADD COLUMN IF NOT EXISTS "RedControlForShare" DOUBLE PRECISION,
    ADD COLUMN IF NOT EXISTS "BlueControlForShare" DOUBLE PRECISION,
    ADD COLUMN IF NOT EXISTS "RedControlAgainstShare" DOUBLE PRECISION,
    ADD COLUMN IF NOT EXISTS "BlueControlAgainstShare" DOUBLE PRECISION,
    ADD COLUMN IF NOT EXISTS "RedRecentControlForShare" DOUBLE PRECISION,
    ADD COLUMN IF NOT EXISTS "BlueRecentControlForShare" DOUBLE PRECISION,
    ADD COLUMN IF NOT EXISTS "RedRecentControlAgainstShare" DOUBLE PRECISION,
    ADD COLUMN IF NOT EXISTS "BlueRecentControlAgainstShare" DOUBLE PRECISION,
    ADD COLUMN IF NOT EXISTS "RedControlHistoryFights" DOUBLE PRECISION,
    ADD COLUMN IF NOT EXISTS "BlueControlHistoryFights" DOUBLE PRECISION;

ALTER TABLE fighters
    ADD COLUMN IF NOT EXISTS "KDLandedPer15" DOUBLE PRECISION,
    ADD COLUMN IF NOT EXISTS "KDAbsorbedPer15" DOUBLE PRECISION,
    ADD COLUMN IF NOT EXISTS "RecentKDLandedPer15" DOUBLE PRECISION,
    ADD COLUMN IF NOT EXISTS "RecentKDAbsorbedPer15" DOUBLE PRECISION,
    ADD COLUMN IF NOT EXISTS "KDHistoryFights" INTEGER,
    ADD COLUMN IF NOT EXISTS "ControlForShare" DOUBLE PRECISION,
    ADD COLUMN IF NOT EXISTS "ControlAgainstShare" DOUBLE PRECISION,
    ADD COLUMN IF NOT EXISTS "RecentControlForShare" DOUBLE PRECISION,
    ADD COLUMN IF NOT EXISTS "RecentControlAgainstShare" DOUBLE PRECISION,
    ADD COLUMN IF NOT EXISTS "ControlHistoryFights" INTEGER;

INSERT INTO feature_contract (id, feature_version, source_table, description)
VALUES (
    'training', 'pit-v3', 'fight_features',
    'Pre-event pit-v2 fighter and bout context plus knockdown and control histories'
)
ON CONFLICT (id) DO UPDATE SET
    feature_version = EXCLUDED.feature_version,
    source_table = EXCLUDED.source_table,
    description = EXCLUDED.description,
    updated_at = now();

-- +goose StatementEnd

-- +goose Down
-- +goose StatementBegin
-- Keep additive historical columns for a reversible model rollback.
-- +goose StatementEnd
