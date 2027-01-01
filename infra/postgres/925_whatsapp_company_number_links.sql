-- WN-10 part 2 (task 7171, D286): the links and the messages of the linked
-- number of a company. Spec: team_chats.md §7.12.8.
--
-- A link with `device_jid` came through that linked device, and it uses that
-- device only. A link with NULL came through the bot of Metorite, as each link
-- of today. `sender_id` is the LID of the member at that device.
--
-- Expand only (R6): two nullable columns, one nullable column on the messages
-- and one on the device. Old code writes NULL and reads the same rows as before.
--
-- `team_send_jid` is the switch "Send to the team". It is on only while it
-- equals `device_jid`, so a new number starts with it off.

BEGIN;

SET LOCAL lock_timeout = '5s';

ALTER TABLE whatsapp_member_links ADD COLUMN IF NOT EXISTS device_jid TEXT;
ALTER TABLE whatsapp_member_links ADD COLUMN IF NOT EXISTS sender_id TEXT;
ALTER TABLE whatsapp_bot_messages ADD COLUMN IF NOT EXISTS device_jid TEXT;
ALTER TABLE team_chat_wa_devices ADD COLUMN IF NOT EXISTS team_send_jid TEXT;

-- "Current" says which organization the shared bot answers for a phone. A
-- company number has one organization, so its link does not compete. The new
-- index holds fewer rows, so each row that was legal stays legal.
CREATE UNIQUE INDEX IF NOT EXISTS uq_whatsapp_member_links_current_bot_phone
    ON whatsapp_member_links (wa_id)
    WHERE is_current AND device_jid IS NULL;
DROP INDEX IF EXISTS uq_whatsapp_member_links_current_phone;

-- One person of one device has one active link.
CREATE UNIQUE INDEX IF NOT EXISTS uq_whatsapp_member_links_active_sender
    ON whatsapp_member_links (organization_id, device_jid, sender_id)
    WHERE status = 'active' AND device_jid IS NOT NULL;

-- The two lookups of the bot see no link of a company number. Only the WHERE
-- clause of each one changes from 550. They belong to `acb_definer`, so this
-- runs the steps of README.md. CREATE OR REPLACE keeps the owner and the grants.
GRANT CREATE ON SCHEMA public TO acb_definer;
SET ROLE acb_definer;

CREATE OR REPLACE FUNCTION public.whatsapp_member_links_for_phone(p_wa_id text)
 RETURNS TABLE(organization_id uuid, member_email text, is_current boolean)
 LANGUAGE plpgsql
 STABLE SECURITY DEFINER
 SET search_path TO 'pg_catalog', 'pg_temp'
AS $function$
#variable_conflict use_column
DECLARE
    sees_all boolean;
BEGIN
    IF p_wa_id IS NULL OR p_wa_id = '' THEN
        RETURN;
    END IF;

    -- current_user is the OWNER inside a DEFINER function. A table with no
    -- RLS shows every row to it. A table with RLS shows every row only to a
    -- superuser or a BYPASSRLS owner.
    SELECT r.rolsuper OR r.rolbypassrls
            OR NOT (c.relrowsecurity OR c.relforcerowsecurity)
            -- 550 (AROH-1c): or a permissive SELECT policy USING (true) for
            -- this owner on this table (acb_definer, with no bypass).
            OR EXISTS (SELECT 1 FROM pg_catalog.pg_policy p
                        WHERE p.polrelid = c.oid
                          AND p.polpermissive
                          AND p.polcmd IN ('r', '*')
                          AND r.oid = ANY (p.polroles)
                          AND pg_catalog.pg_get_expr(p.polqual, p.polrelid) = 'true')
      INTO sees_all
      FROM pg_catalog.pg_roles r, pg_catalog.pg_class c
     WHERE r.rolname = current_user
       AND c.oid = 'public.whatsapp_member_links'::pg_catalog.regclass;

    IF NOT COALESCE(sees_all, false) THEN
        RAISE WARNING
            'whatsapp_member_links_for_phone: the owner % cannot see through '
            'row level security on whatsapp_member_links, so no phone resolves',
            current_user;
        RETURN;
    END IF;

    RETURN QUERY
        SELECT l.organization_id, l.member_email, l.is_current
          FROM public.whatsapp_member_links l
         WHERE l.wa_id = p_wa_id
           AND l.status = 'active'
           AND l.device_jid IS NULL
         ORDER BY l.is_current DESC, l.linked_at;
END
$function$;

CREATE OR REPLACE FUNCTION public.whatsapp_member_link_for_code(p_code_hash text, p_wa_id text)
 RETURNS TABLE(id uuid, organization_id uuid, member_email text, status text, code_expires_at timestamp with time zone)
 LANGUAGE plpgsql
 STABLE SECURITY DEFINER
 SET search_path TO 'pg_catalog', 'pg_temp'
AS $function$
#variable_conflict use_column
DECLARE
    sees_all boolean;
BEGIN
    IF p_code_hash IS NULL OR p_code_hash = ''
       OR p_wa_id IS NULL OR p_wa_id = '' THEN
        RETURN;
    END IF;

    SELECT r.rolsuper OR r.rolbypassrls
            OR NOT (c.relrowsecurity OR c.relforcerowsecurity)
            -- 550 (AROH-1c): or a permissive SELECT policy USING (true) for
            -- this owner on this table (acb_definer, with no bypass).
            OR EXISTS (SELECT 1 FROM pg_catalog.pg_policy p
                        WHERE p.polrelid = c.oid
                          AND p.polpermissive
                          AND p.polcmd IN ('r', '*')
                          AND r.oid = ANY (p.polroles)
                          AND pg_catalog.pg_get_expr(p.polqual, p.polrelid) = 'true')
      INTO sees_all
      FROM pg_catalog.pg_roles r, pg_catalog.pg_class c
     WHERE r.rolname = current_user
       AND c.oid = 'public.whatsapp_member_links'::pg_catalog.regclass;

    IF NOT COALESCE(sees_all, false) THEN
        RAISE WARNING
            'whatsapp_member_link_for_code: the owner % cannot see through '
            'row level security on whatsapp_member_links, so no code resolves',
            current_user;
        RETURN;
    END IF;

    -- A pending row: the code is live. An active row: the same phone sent
    -- the same code again, so the caller answers success and changes
    -- nothing. Any other row, and an active row of another phone, is no row.
    RETURN QUERY
        SELECT l.id, l.organization_id, l.member_email, l.status,
               l.code_expires_at
          FROM public.whatsapp_member_links l
         WHERE l.code_hash = p_code_hash
           AND (   (l.status = 'pending' AND l.code_expires_at > pg_catalog.now())
                OR (l.status = 'active' AND l.wa_id = p_wa_id
                    AND l.device_jid IS NULL));
END
$function$;

RESET ROLE;
REVOKE CREATE ON SCHEMA public FROM acb_definer;

COMMIT;
