-- ============================================================================
-- 875_whatsapp_bot_messages_media.sql: the photo or the document of one message
-- to the WhatsApp bot (FILES-5a, Metorite task 6803).
--
-- What: `whatsapp_bot_messages.media`, nullable JSONB, with no default. NULL
--   means that the message holds no file that Mira reads. Each row of today is
--   NULL.
-- Why:  project-docs/specs/whatsapp_assistant_channel.md §20.2.
--
-- The keys:
--   * `id`, `sha256`  the media id and the hash of Meta. Both go when the path
--                     is written, and when the row ends.
--   * `kind`          `image` or `document`.
--   * `mime`, `name`  the type, and the name that the file gets on disk.
--   * `caption`       true when the member wrote one.
--   * `path`          where the file is in the folder of the chat.
--
-- Expand only (R6): one nullable column with no default, so no row is written
--   again. Old code never names the column. ADD COLUMN with a CHECK scans the
--   table once under its lock, and the table is small. The file sets
--   lock_timeout first, and the runner tries it again on a time-out.
-- Idempotent: ADD COLUMN IF NOT EXISTS carries its own CHECK.
-- Tenancy (R5): the table has FORCE row level security since 238. A new column
--   needs no policy and no grant.
-- Writers: gateway/routes/whatsapp_channel/ alone. The delete of a chat
--   (gateway/routes/chat.py) and infra/staging/minimise.sql set it to NULL.
-- Depends on: 238 (`whatsapp_bot_messages`).
-- The number was booked at build time (R1). Check it again at merge.
-- Fence: tests/unit/test_wac_files_r8.py (R8).
-- ============================================================================

BEGIN;

SET LOCAL lock_timeout = '5s';

ALTER TABLE whatsapp_bot_messages
    ADD COLUMN IF NOT EXISTS media JSONB NULL
    CONSTRAINT whatsapp_bot_messages_media_object
        CHECK (jsonb_typeof(media) = 'object');

COMMENT ON COLUMN whatsapp_bot_messages.media IS
    'FILES-5a (task 6803): the photo or the document of this message. NULL '
    'means none. whatsapp_assistant_channel.md §20.2.';

COMMIT;
