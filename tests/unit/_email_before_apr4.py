"""The record of main for the APR-4 fences (task 6427). DO NOT EDIT.

``test_email_approval_filter.write_record`` made it on base ``1d6ab701ea``,
before the APR-4 edit, with no ``approval`` parameter and the flag off. It
holds the statements, the parameters and the answer of each read of
``CASES``. With the flag off, and with no parameter, today's reads must
equal it, byte for byte (§26.7 APR-4, the lane rule of task 6427).

Make it again from a base sha, from the root of a checkout of the branch:

    mkdir /tmp/apr4-base && git archive <sha> | tar -x -C /tmp/apr4-base
    cp tests/unit/test_email_approval_filter.py /tmp/apr4-base/tests/unit/
    (cd /tmp/apr4-base && EMAIL_APPROVAL_ASK_ORGS= uv run python -m tests.unit.test_email_approval_filter tests/unit/_email_before_apr4.py <sha>)
    cp /tmp/apr4-base/tests/unit/_email_before_apr4.py tests/unit/

Remove this file and the two tests that read it after the flag flips
(APR-5 cleanup): ``TestTheFacet.test_with_the_flag_off_the_facet_is_mains``
and ``TestTheFilter.test_without_the_parameter_the_reads_are_mains``.
"""

MAIN = {'facets_all': {'answer': {'folder': 'all',
                           'labels': {'needs reply': 4, 'newsletter': 11},
                           'total': 30,
                           'uncategorized': 7,
                           'unread': 5},
                'statements': [['SELECT LOWER(TRIM(c)) AS label, COUNT(*) AS n\n'
                                '                  FROM email_messages em\n'
                                '                  JOIN email_accounts ea ON em.account_id = '
                                'ea.id\n'
                                '                  CROSS JOIN LATERAL '
                                "unnest(COALESCE(em.categories, '{}')) AS c\n"
                                '                 WHERE ea.user_id = :user_id AND '
                                'ea.in_all_inboxes AND LOWER(em.folder) <> ALL(:folder_excludes)\n'
                                "                   AND TRIM(c) <> ''\n"
                                '                 GROUP BY 1\n'
                                '                 ORDER BY n DESC\n'
                                '                 LIMIT 40',
                                {'folder_excludes': ['junk', 'trash', 'sent', 'drafts'],
                                 'known_labels': ['newsletter',
                                                  'marketing',
                                                  'receipt',
                                                  'calendar',
                                                  'notification',
                                                  'cold email',
                                                  'actioned',
                                                  'awaiting reply',
                                                  'done',
                                                  'follow-up',
                                                  'fyi',
                                                  'needs reply',
                                                  'reply',
                                                  'to reply'],
                                 'user_id': 'u@example.com'}],
                               ['SELECT COUNT(*) AS total,\n'
                                '                       COUNT(*) FILTER (WHERE em.is_read = false) '
                                'AS unread,\n'
                                '                       COUNT(*) FILTER (WHERE '
                                "(LOWER(COALESCE(em.folder, '')) NOT IN ('sent', 'drafts', "
                                "'outbox') AND NOT EXISTS (SELECT 1 FROM "
                                "unnest(COALESCE(em.categories, '{}')) AS c WHERE LOWER(TRIM(c)) = "
                                'ANY(:known_labels)))) AS uncategorized\n'
                                '                  FROM email_messages em\n'
                                '                  JOIN email_accounts ea ON em.account_id = '
                                'ea.id\n'
                                '                 WHERE ea.user_id = :user_id AND '
                                'ea.in_all_inboxes AND LOWER(em.folder) <> ALL(:folder_excludes)',
                                {'folder_excludes': ['junk', 'trash', 'sent', 'drafts'],
                                 'known_labels': ['newsletter',
                                                  'marketing',
                                                  'receipt',
                                                  'calendar',
                                                  'notification',
                                                  'cold email',
                                                  'actioned',
                                                  'awaiting reply',
                                                  'done',
                                                  'follow-up',
                                                  'fyi',
                                                  'needs reply',
                                                  'reply',
                                                  'to reply'],
                                 'user_id': 'u@example.com'}]]},
 'facets_inbox': {'answer': {'folder': 'inbox',
                             'labels': {'needs reply': 4, 'newsletter': 11},
                             'total': 30,
                             'uncategorized': 7,
                             'unread': 5},
                  'statements': [['SELECT LOWER(TRIM(c)) AS label, COUNT(*) AS n\n'
                                  '                  FROM email_messages em\n'
                                  '                  JOIN email_accounts ea ON em.account_id = '
                                  'ea.id\n'
                                  '                  CROSS JOIN LATERAL '
                                  "unnest(COALESCE(em.categories, '{}')) AS c\n"
                                  '                 WHERE ea.user_id = :user_id AND em.account_id '
                                  '= :account_id AND LOWER(em.folder) = LOWER(:folder)\n'
                                  "                   AND TRIM(c) <> ''\n"
                                  '                 GROUP BY 1\n'
                                  '                 ORDER BY n DESC\n'
                                  '                 LIMIT 40',
                                  {'account_id': 'a0000000-0000-4000-8000-000000000001',
                                   'folder': 'inbox',
                                   'known_labels': ['newsletter',
                                                    'marketing',
                                                    'receipt',
                                                    'calendar',
                                                    'notification',
                                                    'cold email',
                                                    'actioned',
                                                    'awaiting reply',
                                                    'done',
                                                    'follow-up',
                                                    'fyi',
                                                    'needs reply',
                                                    'reply',
                                                    'to reply'],
                                   'user_id': 'u@example.com'}],
                                 ['SELECT COUNT(*) AS total,\n'
                                  '                       COUNT(*) FILTER (WHERE em.is_read = '
                                  'false) AS unread,\n'
                                  '                       COUNT(*) FILTER (WHERE '
                                  "(LOWER(COALESCE(em.folder, '')) NOT IN ('sent', 'drafts', "
                                  "'outbox') AND NOT EXISTS (SELECT 1 FROM "
                                  "unnest(COALESCE(em.categories, '{}')) AS c WHERE LOWER(TRIM(c)) "
                                  '= ANY(:known_labels)))) AS uncategorized\n'
                                  '                  FROM email_messages em\n'
                                  '                  JOIN email_accounts ea ON em.account_id = '
                                  'ea.id\n'
                                  '                 WHERE ea.user_id = :user_id AND em.account_id '
                                  '= :account_id AND LOWER(em.folder) = LOWER(:folder)',
                                  {'account_id': 'a0000000-0000-4000-8000-000000000001',
                                   'folder': 'inbox',
                                   'known_labels': ['newsletter',
                                                    'marketing',
                                                    'receipt',
                                                    'calendar',
                                                    'notification',
                                                    'cold email',
                                                    'actioned',
                                                    'awaiting reply',
                                                    'done',
                                                    'follow-up',
                                                    'fyi',
                                                    'needs reply',
                                                    'reply',
                                                    'to reply'],
                                   'user_id': 'u@example.com'}]]},
 'list_collapsed': {'answer': {'emails': [], 'page': 1, 'page_size': 50, 'total': 0},
                    'statements': [["SELECT COUNT(DISTINCT (em.account_id::text || ':' || "
                                    'COALESCE(em.thread_id, em.id::text)))\n'
                                    '                FROM email_messages em\n'
                                    '                JOIN email_accounts ea ON em.account_id = '
                                    'ea.id\n'
                                    '                WHERE ea.user_id = :user_id AND em.account_id '
                                    '= :account_id AND LOWER(em.folder) = LOWER(:folder) AND '
                                    '(em.snoozed_until IS NULL OR em.snoozed_until <= now())',
                                    {'account_id': 'a0000000-0000-4000-8000-000000000001',
                                     'folder': 'inbox',
                                     'limit': 50,
                                     'offset': 0,
                                     'user_id': 'u@example.com'}],
                                   ['SELECT * FROM (\n'
                                    '                            SELECT DISTINCT ON '
                                    "((em.account_id::text || ':' || COALESCE(em.thread_id, "
                                    'em.id::text))) em.id, em.provider_message_id, em.thread_id,\n'
                                    '                   em.account_id, em.folder, em.labels,\n'
                                    '                   em.from_address, em.to_addresses,\n'
                                    '                   em.cc_addresses, em.bcc_addresses,\n'
                                    '                   em.subject, em.body_text, em.body_html,\n'
                                    '                   em.snippet, em.has_attachments,\n'
                                    '                   em.is_read, em.is_starred, em.is_flagged,\n'
                                    '                   em.importance, em.categories,\n'
                                    '                   em.received_at, em.synced_at, '
                                    'em.snoozed_until\n'
                                    '                            FROM email_messages em\n'
                                    '                            JOIN email_accounts ea ON '
                                    'em.account_id = ea.id\n'
                                    '                            WHERE ea.user_id = :user_id AND '
                                    'em.account_id = :account_id AND LOWER(em.folder) = '
                                    'LOWER(:folder) AND (em.snoozed_until IS NULL OR '
                                    'em.snoozed_until <= now())\n'
                                    '                            ORDER BY (em.account_id::text || '
                                    "':' || COALESCE(em.thread_id, em.id::text)), em.received_at "
                                    'DESC NULLS LAST\n'
                                    '                        ) conv\n'
                                    '                        ORDER BY received_at DESC NULLS LAST, '
                                    'id DESC\n'
                                    '                        LIMIT :limit OFFSET :offset',
                                    {'account_id': 'a0000000-0000-4000-8000-000000000001',
                                     'folder': 'inbox',
                                     'limit': 50,
                                     'offset': 0,
                                     'user_id': 'u@example.com'}]]},
 'list_flat_all': {'answer': {'emails': [], 'page': 1, 'page_size': 50, 'total': 0},
                   'statements': [['SELECT COUNT(*)\n'
                                   '                FROM email_messages em\n'
                                   '                JOIN email_accounts ea ON em.account_id = '
                                   'ea.id\n'
                                   '                WHERE ea.user_id = :user_id AND '
                                   'ea.in_all_inboxes AND LOWER(em.folder) <> '
                                   'ALL(:folder_excludes) AND (em.snoozed_until IS NULL OR '
                                   'em.snoozed_until <= now())',
                                   {'folder_excludes': ['junk', 'trash', 'sent', 'drafts'],
                                    'limit': 50,
                                    'offset': 0,
                                    'user_id': 'u@example.com'}],
                                  ['SELECT em.id, em.provider_message_id, em.thread_id,\n'
                                   '                   em.account_id, em.folder, em.labels,\n'
                                   '                   em.from_address, em.to_addresses,\n'
                                   '                   em.cc_addresses, em.bcc_addresses,\n'
                                   '                   em.subject, em.body_text, em.body_html,\n'
                                   '                   em.snippet, em.has_attachments,\n'
                                   '                   em.is_read, em.is_starred, em.is_flagged,\n'
                                   '                   em.importance, em.categories,\n'
                                   '                   em.received_at, em.synced_at, '
                                   'em.snoozed_until\n'
                                   '                        FROM email_messages em\n'
                                   '                        JOIN email_accounts ea ON '
                                   'em.account_id = ea.id\n'
                                   '                        WHERE ea.user_id = :user_id AND '
                                   'ea.in_all_inboxes AND LOWER(em.folder) <> '
                                   'ALL(:folder_excludes) AND (em.snoozed_until IS NULL OR '
                                   'em.snoozed_until <= now())\n'
                                   '                        ORDER BY em.received_at DESC NULLS '
                                   'LAST, em.id DESC\n'
                                   '                        LIMIT :limit OFFSET :offset',
                                   {'folder_excludes': ['junk', 'trash', 'sent', 'drafts'],
                                    'limit': 50,
                                    'offset': 0,
                                    'user_id': 'u@example.com'}]]},
 'list_unread': {'answer': {'emails': [], 'page': 1, 'page_size': 50, 'total': 0},
                 'statements': [["SELECT COUNT(DISTINCT (em.account_id::text || ':' || "
                                 'COALESCE(em.thread_id, em.id::text)))\n'
                                 '                FROM email_messages em\n'
                                 '                JOIN email_accounts ea ON em.account_id = ea.id\n'
                                 '                WHERE ea.user_id = :user_id AND em.account_id = '
                                 ':account_id AND LOWER(em.folder) = LOWER(:folder) AND '
                                 '(em.snoozed_until IS NULL OR em.snoozed_until <= now()) AND '
                                 "(:label = ANY(COALESCE(em.labels, '{}')) OR :label = "
                                 'ANY(em.categories)) AND em.is_read = :is_read',
                                 {'account_id': 'a0000000-0000-4000-8000-000000000001',
                                  'folder': 'inbox',
                                  'is_read': False,
                                  'label': 'Needs Reply',
                                  'limit': 50,
                                  'offset': 0,
                                  'user_id': 'u@example.com'}],
                                ['SELECT * FROM (\n'
                                 '                            SELECT DISTINCT ON '
                                 "((em.account_id::text || ':' || COALESCE(em.thread_id, "
                                 'em.id::text))) em.id, em.provider_message_id, em.thread_id,\n'
                                 '                   em.account_id, em.folder, em.labels,\n'
                                 '                   em.from_address, em.to_addresses,\n'
                                 '                   em.cc_addresses, em.bcc_addresses,\n'
                                 '                   em.subject, em.body_text, em.body_html,\n'
                                 '                   em.snippet, em.has_attachments,\n'
                                 '                   em.is_read, em.is_starred, em.is_flagged,\n'
                                 '                   em.importance, em.categories,\n'
                                 '                   em.received_at, em.synced_at, '
                                 'em.snoozed_until\n'
                                 '                            FROM email_messages em\n'
                                 '                            JOIN email_accounts ea ON '
                                 'em.account_id = ea.id\n'
                                 '                            WHERE ea.user_id = :user_id AND '
                                 'em.account_id = :account_id AND LOWER(em.folder) = '
                                 'LOWER(:folder) AND (em.snoozed_until IS NULL OR em.snoozed_until '
                                 "<= now()) AND (:label = ANY(COALESCE(em.labels, '{}')) OR :label "
                                 '= ANY(em.categories)) AND em.is_read = :is_read\n'
                                 "                            ORDER BY (em.account_id::text || ':' "
                                 '|| COALESCE(em.thread_id, em.id::text)), em.received_at DESC '
                                 'NULLS LAST\n'
                                 '                        ) conv\n'
                                 '                        ORDER BY received_at DESC NULLS LAST, id '
                                 'DESC\n'
                                 '                        LIMIT :limit OFFSET :offset',
                                 {'account_id': 'a0000000-0000-4000-8000-000000000001',
                                  'folder': 'inbox',
                                  'is_read': False,
                                  'label': 'Needs Reply',
                                  'limit': 50,
                                  'offset': 0,
                                  'user_id': 'u@example.com'}]]},
 'search_all': {'answer': {'broadened': False,
                           'emails': [],
                           'hybrid': False,
                           'page': 1,
                           'page_size': 50,
                           'query': '',
                           'total': 0},
                'statements': [['SELECT COUNT(*) FROM email_messages em WHERE em.account_id IN '
                                '(SELECT id FROM email_accounts WHERE user_id = :uid AND '
                                'in_all_inboxes) AND LOWER(em.folder) <> ALL(:folder_excludes) AND '
                                'em.is_read = :is_read',
                                {'folder_excludes': ['junk', 'trash'],
                                 'is_read': False,
                                 'q': '',
                                 'uid': 'u@example.com'}],
                               ['SELECT em.id, em.provider_message_id, em.thread_id,\n'
                                '                           em.account_id, em.folder, em.labels,\n'
                                '                           em.from_address, em.to_addresses,\n'
                                '                           em.cc_addresses, em.bcc_addresses,\n'
                                "                           em.subject, '' AS body_text, NULL AS "
                                'body_html,\n'
                                '                           em.snippet, em.has_attachments,\n'
                                '                           em.is_read, em.is_starred, '
                                'em.is_flagged,\n'
                                '                           em.importance, em.categories,\n'
                                '                           em.received_at, em.synced_at,\n'
                                '                           0.0 AS rank,\n'
                                '                           0.0 AS sim,\n'
                                "                           '' AS highlight\n"
                                '                      FROM email_messages em\n'
                                '                      \n'
                                '                     WHERE em.account_id IN (SELECT id FROM '
                                'email_accounts WHERE user_id = :uid AND in_all_inboxes) AND '
                                'LOWER(em.folder) <> ALL(:folder_excludes) AND em.is_read = '
                                ':is_read\n'
                                '                     ORDER BY em.received_at DESC NULLS LAST, '
                                'em.id DESC\n'
                                '                     LIMIT :limit OFFSET :offset',
                                {'folder_excludes': ['junk', 'trash'],
                                 'is_read': False,
                                 'limit': 50,
                                 'offset': 0,
                                 'q': '',
                                 'uid': 'u@example.com'}]]},
 'search_pills': {'answer': {'broadened': False,
                             'emails': [],
                             'hybrid': False,
                             'page': 1,
                             'page_size': 50,
                             'query': '',
                             'total': 0},
                  'statements': [['SELECT COUNT(*) FROM email_messages em WHERE em.account_id IN '
                                  '(SELECT id FROM email_accounts WHERE user_id = :uid AND '
                                  'in_all_inboxes) AND LOWER(em.folder) = LOWER(:folder) AND '
                                  "(EXISTS (SELECT 1 FROM unnest(COALESCE(em.labels, '{}')) AS l "
                                  'WHERE LOWER(TRIM(l)) = :tag_0) OR EXISTS (SELECT 1 FROM '
                                  "unnest(COALESCE(em.categories, '{}')) AS c WHERE LOWER(TRIM(c)) "
                                  '= :tag_0))',
                                  {'folder': 'inbox',
                                   'q': '',
                                   'tag_0': 'needs reply',
                                   'uid': 'u@example.com'}],
                                 ['SELECT em.id, em.provider_message_id, em.thread_id,\n'
                                  '                           em.account_id, em.folder, '
                                  'em.labels,\n'
                                  '                           em.from_address, em.to_addresses,\n'
                                  '                           em.cc_addresses, em.bcc_addresses,\n'
                                  "                           em.subject, '' AS body_text, NULL AS "
                                  'body_html,\n'
                                  '                           em.snippet, em.has_attachments,\n'
                                  '                           em.is_read, em.is_starred, '
                                  'em.is_flagged,\n'
                                  '                           em.importance, em.categories,\n'
                                  '                           em.received_at, em.synced_at,\n'
                                  '                           0.0 AS rank,\n'
                                  '                           0.0 AS sim,\n'
                                  "                           '' AS highlight\n"
                                  '                      FROM email_messages em\n'
                                  '                      \n'
                                  '                     WHERE em.account_id IN (SELECT id FROM '
                                  'email_accounts WHERE user_id = :uid AND in_all_inboxes) AND '
                                  'LOWER(em.folder) = LOWER(:folder) AND (EXISTS (SELECT 1 FROM '
                                  "unnest(COALESCE(em.labels, '{}')) AS l WHERE LOWER(TRIM(l)) = "
                                  ':tag_0) OR EXISTS (SELECT 1 FROM unnest(COALESCE(em.categories, '
                                  "'{}')) AS c WHERE LOWER(TRIM(c)) = :tag_0))\n"
                                  '                     ORDER BY em.received_at DESC NULLS LAST, '
                                  'em.id DESC\n'
                                  '                     LIMIT :limit OFFSET :offset',
                                  {'folder': 'inbox',
                                   'limit': 50,
                                   'offset': 0,
                                   'q': '',
                                   'tag_0': 'needs reply',
                                   'uid': 'u@example.com'}]]}}
