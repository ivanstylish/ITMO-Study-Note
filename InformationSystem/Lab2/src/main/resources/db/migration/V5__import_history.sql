ALTER TABLE "${flyway:defaultSchema}".app_user
    ADD COLUMN is_admin boolean NOT NULL DEFAULT false;

CREATE TABLE "${flyway:defaultSchema}".import_history (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    username varchar(32) NOT NULL REFERENCES "${flyway:defaultSchema}".app_user(username),
    started_at timestamp NOT NULL DEFAULT (now() AT TIME ZONE 'UTC'),
    status varchar(12) NOT NULL DEFAULT 'IN_PROGRESS',
    created_count integer,
    CHECK ((status = 'SUCCEEDED' AND created_count IS NOT NULL AND created_count > 0)
        OR (status IN ('IN_PROGRESS', 'FAILED') AND created_count IS NULL))
);
CREATE INDEX import_history_username_idx
    ON "${flyway:defaultSchema}".import_history (username, id DESC);
