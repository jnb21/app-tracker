-- A new email template: "someone tried to create an account with your email" (decision 10).
-- 011 created the list of allowed templates. A migration that has run is never edited
-- (decision 3), so this one replaces the constraint with the longer list.

ALTER TABLE email_outbox DROP CONSTRAINT email_outbox_template_check;

ALTER TABLE email_outbox ADD CONSTRAINT email_outbox_template_check
    CHECK (template IN ('verify_email', 'signup_attempt', 'reset_password', 'change_email',
                        'email_change_notice', 'deletion_notice', 'reminder', 'follow_up'));
