# How major vendors structure admin roles

Research date: 28 December 2026. All sources are vendor documentation pages unless a line says otherwise.
Some facts come from search summaries of the cited page. Check the page before you quote one.

## 1. Stripe

### Top role and its exclusive powers
- The account owner is a special Administrator who can do everything, including closing the account. https://docs.stripe.com/get-started/account/teams/roles
- Only the owner can transfer ownership. https://support.stripe.com/questions/change-the-owner-of-a-stripe-account
- The account creator gets Super Administrator. https://docs.stripe.com/get-started/account/teams/roles
- Only a Super Administrator can assign Super Administrator. https://docs.stripe.com/get-started/account/teams/roles
- Administrators cannot delete the default bank account or change the owner. https://docs.stripe.com/get-started/account/teams/roles
- IAM Administrator manages members only. It can remove Super Administrators, but cannot assign Administrator or Super Administrator. https://docs.stripe.com/get-started/account/teams/roles

### Count and lock-out
- There is exactly one owner per account. https://docs.stripe.com/get-started/account/teams/roles
- Stripe advises the lowest permission that the job of the user needs. https://docs.stripe.com/get-started/account/teams
- If the owner left the company, Stripe Support handles a verified transfer. https://support.stripe.com/questions/change-the-owner-of-a-stripe-account
- Not confirmed: advice on how many Super Administrators to have.

### Scope
- Roles apply to the whole organization or to chosen accounts. https://docs.stripe.com/get-started/account/orgs/team
- Organization roles are inherited by every account, and an account role cannot reduce them. https://docs.stripe.com/get-started/account/orgs/team
- An admin selects roles, then selects accounts. https://docs.stripe.com/get-started/account/orgs/team
- Not confirmed: scope by single customer, and how lists, search and reports enforce account scope.

### Self-raise and last admin
- The owner cannot leave before transferring ownership. https://support.stripe.com/questions/removing-yourself-from-an-existing-stripe-account
- Not confirmed: whether a user can edit their own role.
- Not confirmed: whether the last Super Administrator can be removed.

### Audit
- Activity logs record role changes as `user_roles_updated` and `user_roles_deleted`. https://docs.stripe.com/activity-logs
- Each entry has an actor, timestamp, affected resources and context. Retention is six months. https://docs.stripe.com/activity-logs
- The source of a role change is recorded as dashboard, SCIM or SSO. https://docs.stripe.com/activity-logs
- Not confirmed: field names for the target user, old role and new role.

## 2. Google Workspace Admin

### Top role and its exclusive powers
- Super admin is the top role. Only super admins create and assign admin roles. https://knowledge.workspace.google.com/admin/users/prebuilt-administrator-roles
- Only super admins manage other admins, including their passwords. https://knowledge.workspace.google.com/admin/users/prebuilt-administrator-roles
- Only super admins set up SAML apps and grant domain-wide delegation. https://knowledge.workspace.google.com/admin/users/prebuilt-administrator-roles
- Prebuilt roles include Groups Admin, User Management Admin, Help Desk Admin and Services Admin. https://knowledge.workspace.google.com/admin/users/prebuilt-administrator-roles
- Custom roles are also available. https://knowledge.workspace.google.com/admin/users/create-edit-and-delete-custom-admin-roles

### Count and lock-out
- "More than one super administrator account, each managed by a separate individual." https://knowledge.workspace.google.com/admin/users/security-best-practices-for-administrator-accounts
- Super admins use a separate account for daily work, and sign in as super admin only when needed. https://knowledge.workspace.google.com/admin/users/security-best-practices-for-administrator-accounts
- Super admin self-recovery is off by default for new and most current customers. https://knowledge.workspace.google.com/admin/users/security-best-practices-for-administrator-accounts
- Not confirmed: a maximum number on the Workspace page. Section 3 gives Google's emergency account range.

### Scope
- Roles default to the whole organization. Some can be limited to organizational units. https://knowledge.workspace.google.com/admin/users/assign-specific-admin-roles
- User Management Admin and Help Desk Admin can be limited to organizational units. https://knowledge.workspace.google.com/admin/users/prebuilt-administrator-roles
- Super Admin cannot be assigned to a group. https://knowledge.workspace.google.com/admin/users/assign-specific-admin-roles
- Not confirmed: how organizational unit scope filters lists, search and reports.

### Self-raise and last admin
- "You can't unassign a role from yourself." https://knowledge.workspace.google.com/admin/users/assign-specific-admin-roles
- You cannot delete your own admin account. Another super admin must do it. https://support.google.com/a/answer/9011447
- Optional multi-party approval makes a second admin approve role removal. The request expires after 3 days. https://knowledge.workspace.google.com/admin/users/remove-google-workspace-administrator-privileges
- Not confirmed: that the last super admin cannot be removed. Only community threads say so.

### Audit
- Events `ASSIGN_ROLE` and `UNASSIGN_ROLE` record role name, user email and organizational unit. https://developers.google.com/workspace/admin/reports/v1/appendix/activity/admin-delegated-admin-settings
- Each event names one role, so there is no old and new pair. https://developers.google.com/workspace/admin/reports/v1/appendix/activity/admin-delegated-admin-settings
- Not confirmed: the actor field name. The page read did not define it.

## 3. Google Cloud IAM

### Top role and its exclusive powers
- The super admin grants the first Organization Administrator. https://docs.cloud.google.com/resource-manager/docs/super-admin-best-practices
- Organization Administrator manages IAM policies on the organization, folders and projects. https://docs.cloud.google.com/resource-manager/docs/access-control-org
- Super admin permissions are not needed for daily administration. https://docs.cloud.google.com/resource-manager/docs/super-admin-best-practices
- Not confirmed: a full list of actions that only super admin can do.

### Count and lock-out
- "A minimum of two and a maximum of five emergency access users." https://docs.cloud.google.com/architecture/security/best-practices-continuous-access-to-google-cloud
- Emergency users hold super admin, so "don't create too many of them." https://docs.cloud.google.com/architecture/security/best-practices-continuous-access-to-google-cloud
- Give each emergency user two or more security keys. Keep these users outside SSO. https://docs.cloud.google.com/architecture/security/best-practices-continuous-access-to-google-cloud
- Keep the super admin out of the daily Organization Administrator group. https://docs.cloud.google.com/resource-manager/docs/super-admin-best-practices
- A detection template flags any use of a breakglass account. https://docs.cloud.google.com/security-command-center/docs/custom-modules-etd-overview

### Scope
- "Grant roles at the smallest scope needed." https://docs.cloud.google.com/iam/docs/using-iam-securely
- A role binding sits on a resource, and child resources inherit it. https://docs.cloud.google.com/iam/docs/using-iam-securely
- Avoid basic roles in production. Grant roles to groups where possible. https://docs.cloud.google.com/iam/docs/using-iam-securely
- Not confirmed: that every list and search filters by resource binding.

### Self-raise and last admin
- `setIamPolicy` lets the holder grant all other permissions, so assign it with care. https://docs.cloud.google.com/resource-manager/docs/access-control-org
- So a holder can in effect raise their own access. This is our inference from that page.
- Not confirmed: whether the last Organization Administrator can be removed.

### Audit
- Policy changes are logged as `SetIamPolicy` entries. https://docs.cloud.google.com/iam/docs/review-iam-policy-history
- Each binding delta records action, role and member. https://docs.cloud.google.com/iam/docs/audit-logging/examples-service-accounts
- The actor is `authenticationInfo.principalEmail`. https://docs.cloud.google.com/iam/docs/audit-logging/examples-service-accounts
- A role change appears as a removal and an addition. https://docs.cloud.google.com/iam/docs/audit-logging/examples-service-accounts

## 4. AWS

### Top role and its exclusive powers
- The root user is the sign-in identity with complete access to the account. https://docs.aws.amazon.com/IAM/latest/UserGuide/id_root-user.html
- Only root can close a standalone account or change its root email and password. https://docs.aws.amazon.com/IAM/latest/UserGuide/id_root-user.html
- Some billing tasks are root only. https://docs.aws.amazon.com/IAM/latest/UserGuide/id_root-user.html
- Daily work uses IAM Identity Center users, not root. https://docs.aws.amazon.com/IAM/latest/UserGuide/root-user-best-practices.html

### Count and lock-out
- There is one root identity per account. https://docs.aws.amazon.com/IAM/latest/UserGuide/id_root-user.html
- "Use multi-person approval for root user sign-in wherever possible." https://docs.aws.amazon.com/IAM/latest/UserGuide/root-user-best-practices.html
- Use a group email address, and several MFA devices. https://docs.aws.amazon.com/IAM/latest/UserGuide/root-user-best-practices.html
- Split control of the recovery email and recovery phone between two groups. https://docs.aws.amazon.com/IAM/latest/UserGuide/root-user-best-practices.html
- Remove root credentials from member accounts. https://docs.aws.amazon.com/IAM/latest/UserGuide/root-user-best-practices.html
- Create as few break-glass users as possible. https://docs.aws.amazon.com/wellarchitected/2025-02-25/framework/sec_permissions_emergency_process.html

### Scope
- An assignment joins a user or group, a permission set and an AWS account. https://docs.aws.amazon.com/singlesignon/latest/userguide/assignusers.html
- Each assignment creates an IAM role in that account, so IAM enforces it. https://docs.aws.amazon.com/singlesignon/latest/userguide/assignusers.html
- Assigning access to the management account needs extra privileged policies. https://docs.aws.amazon.com/singlesignon/latest/userguide/howtodelegatessoaccess.html
- Permissions boundaries can stop delegated admins from escalating. https://docs.aws.amazon.com/prescriptive-guidance/latest/transitioning-to-multiple-aws-accounts/creating-a-permissions-boundary.html

### Self-raise and last admin
- If the only IAM administrator revokes their own permissions, root can restore them. https://docs.aws.amazon.com/IAM/latest/UserGuide/id_root-user.html
- So AWS does not block that case. Root is the recovery path.
- Not confirmed: any default block on an Identity Center admin raising their own access.

### Audit
- CloudTrail logs `CreateAccountAssignment` and `DeleteAccountAssignment`. https://docs.aws.amazon.com/singlesignon/latest/userguide/sso-info-in-cloudtrail.html
- CloudTrail shows the request, source IP, requester and time. https://docs.aws.amazon.com/singlesignon/latest/userguide/logging-using-cloudtrail.html
- Not confirmed: the request parameter names for target, or any old and new role pair.

## 5. Cloudflare

### Top role and its exclusive powers
- Super Administrator can edit any setting, buy, update billing and manage members. https://developers.cloudflare.com/fundamentals/manage-members/roles/
- It can revoke other Super Administrators. https://developers.cloudflare.com/fundamentals/manage-members/roles/
- Administrator cannot manage members or the billing profile. https://developers.cloudflare.com/fundamentals/manage-members/roles/
- Not confirmed: that each power is exclusive. Another role can also create account API tokens.

### Count and lock-out
- "Cloudflare recommends having more than one user as Super Administrators for your accounts." https://developers.cloudflare.com/fundamentals/account/change-super-admin/
- To replace one, add the new Super Administrator first, then remove the old one. https://developers.cloudflare.com/fundamentals/account/change-super-admin/

### Scope
- Roles are account-scoped, domain-scoped or resource-scoped. Resource scope is in beta. https://developers.cloudflare.com/fundamentals/manage-members/roles/
- A member holds policies. Each policy has one scope and matching roles. https://developers.cloudflare.com/fundamentals/manage-members/scope/
- A scope can be one domain, a domain group or specific resources. https://developers.cloudflare.com/fundamentals/manage-members/scope/
- Not confirmed: how the server filters lists, search and reports by scope.

### Self-raise and last admin
- Not confirmed: whether a member can edit their own role.
- Not confirmed: a documented block on the last Super Administrator. A community thread reports error 1003. https://community.cloudflare.com/t/accidentally-created-a-second-account-and-cannot-leave-as-the-only-administrator/959855

### Audit
- Entries hold actor email and IP, action, time, result, resource, request and response. https://developers.cloudflare.com/fundamentals/account/account-security/audit-logs/
- Membership endpoints are covered. https://developers.cloudflare.com/fundamentals/account/account-security/audit-logs/
- Not confirmed: the exact entry for a role change, with old and new role.

## 6. Salesforce

### Top role and its exclusive powers
- The System Administrator profile holds View All Data and Modify All Data. https://help.salesforce.com/s/articleView?id=platform.users_profiles_view_all_mod_all.htm&type=5
- These permissions override sharing settings. https://help.salesforce.com/s/articleView?id=platform.users_profiles_view_all_mod_all.htm&type=5
- Delegated admins cannot assign profiles that hold Modify All Data. https://help.salesforce.com/s/articleView?id=000385384&type=1
- Not confirmed: a list of actions that only System Administrator can do.

### Count and lock-out
- "Maintain at least two active System Administrators at all times." https://help.salesforce.com/s/articleView?id=000385477&language=en_US&type=1
- Separate duties between two or more administrators. https://help.salesforce.com/s/articleView?id=platform.users_separation_duties.htm&language=en_US&type=5

### Scope of customer visibility
- Users higher in the role hierarchy see the records of users below them. https://architect.salesforce.com/fundamentals/platform-sharing-architecture
- Custom objects can turn hierarchy access off. https://help.salesforce.com/s/articleView?id=000385383&language=en_US&type=1
- Account teams give per-account access. Owners, people above them and admins add members. https://architect.salesforce.com/fundamentals/platform-sharing-architecture
- Territory hierarchies give access separately from the role hierarchy. https://architect.salesforce.com/fundamentals/platform-sharing-architecture
- Restriction rules apply to list views, reports, search, lookups and queries. https://architect.salesforce.com/fundamentals/platform-sharing-architecture
- List views and reports show only records the user can access. https://help.salesforce.com/s/articleView?id=000385383&language=en_US&type=1

### Self-raise and last admin
- A delegated admin with Manage Users can act outside the delegated limits. https://help.salesforce.com/s/articleView?id=platform.admin_delegate.htm&language=en_US
- Not confirmed: whether an admin can grant themselves permissions.
- Not confirmed: a block on deactivating the last System Administrator.

### Audit
- Setup Audit Trail records date, user and change. It includes user, role and profile changes. https://help.salesforce.com/s/articleView?language=en_US&id=xcloud.admin_monitorsetup.htm&type=5
- It covers at least 180 days. https://developer.salesforce.com/docs/platform/object-reference/references/standard-objects/object-setupaudittrail.html
- Not confirmed: separate fields for target, old role and new role.

## 7. Zendesk

### Top role and its exclusive powers
- The account owner is a type of administrator, and there is only one. https://support.zendesk.com/hc/en-us/articles/4408883763866
- Only the owner changes the plan, seats, payment method and invoices. https://support.zendesk.com/hc/en-us/articles/4408846746778-Understanding-account-owner-permissions
- Only the owner cancels the account or transfers ownership. https://support.zendesk.com/hc/en-us/articles/4408846746778-Understanding-account-owner-permissions

### Count and lock-out
- Ownership moves only when the current owner transfers it. https://support.zendesk.com/hc/en-us/articles/4408822084634-Finding-and-changing-the-account-owner
- Not confirmed: advice on how many admins to have.

### Scope
- Ticket access can be limited to assigned, organization, group, or group plus public groups. https://support.zendesk.com/hc/en-us/articles/4408882153882
- Every agent belongs to at least one group. https://support.zendesk.com/hc/en-us/articles/4408883763866
- Lower plans set the limit on the profile. Enterprise sets it in a custom role. https://support.zendesk.com/hc/en-us/articles/4408885821978-Can-group-permissions-prevent-agents-from-searching-other-tickets
- Search hides other tickets, and a direct URL shows access denied. https://support.zendesk.com/hc/en-us/articles/4408885821978-Can-group-permissions-prevent-agents-from-searching-other-tickets
- User and organization search are not limited by ticket groups. https://support.zendesk.com/hc/en-us/articles/4408885821978-Can-group-permissions-prevent-agents-from-searching-other-tickets
- A custom role can limit reporting data to the agent's brands and groups. https://support.zendesk.com/hc/en-us/articles/4408882153882

### Self-raise and last admin
- "Agents can't modify their own role assignments or permissions." https://support.zendesk.com/hc/en-us/articles/4408882153882
- "No, you cannot edit your own agent role." https://support.zendesk.com/hc/en-us/articles/4408823811098-Can-I-change-my-own-user-role-in-Zendesk-Support
- The permission to create roles does not include assigning them. https://support.zendesk.com/hc/en-us/articles/4408882153882
- Not confirmed: whether admins and the owner are bound by the self-edit rule.
- Not confirmed: whether the last admin can be demoted.

### Audit
- Entries hold actor, IP address, item, action, description and time. https://developer.zendesk.com/api-reference/ticketing/account-configuration/audit_logs/
- The sample description reads "Role changed from Administrator to End User." https://developer.zendesk.com/api-reference/ticketing/account-configuration/audit_logs/
- Old and new roles are in text, not separate fields. https://developer.zendesk.com/api-reference/ticketing/account-configuration/audit_logs/
- The audit log needs an Enterprise plan or above. https://support.zendesk.com/hc/en-us/articles/4408828001434-Viewing-the-audit-log-for-changes-to-your-account

## 8. GitHub

### Top role and its exclusive powers
- Organization owners have complete administrative access. https://docs.github.com/en/organizations/managing-peoples-access-to-your-organization-with-roles/roles-in-an-organization
- Only owners can delete the organization. https://docs.github.com/en/organizations/managing-peoples-access-to-your-organization-with-roles/permissions-of-predefined-organization-roles
- Only owners can read the audit log. https://docs.github.com/en/organizations/keeping-your-organization-secure/managing-security-settings-for-your-organization/reviewing-the-audit-log-for-your-organization
- Billing is shared with billing managers. https://docs.github.com/en/organizations/managing-peoples-access-to-your-organization-with-roles/permissions-of-predefined-organization-roles

### Count and lock-out
- "Your organization should have at least two owners." https://docs.github.com/en/organizations/managing-peoples-access-to-your-organization-with-roles/maintaining-ownership-continuity-for-your-organization
- Keep owner access limited. https://docs.github.com/en/organizations/managing-peoples-access-to-your-organization-with-roles/roles-in-an-organization

### Scope
- Teams and people get a role per repository. Only repository Admin manages that access. https://docs.github.com/en/organizations/managing-user-access-to-your-organizations-repositories/managing-repository-roles/repository-roles-for-an-organization
- Owners have admin access to every repository. https://docs.github.com/en/organizations/managing-user-access-to-your-organizations-repositories/managing-repository-roles/repository-roles-for-an-organization
- The search API returns only resources the caller can access. https://docs.github.com/en/rest/search/search

### Self-raise and last admin
- Owners can change other members' and owners' roles, but not their own. https://docs.github.com/en/organizations/managing-peoples-access-to-your-organization-with-roles/maintaining-ownership-continuity-for-your-organization
- A sole owner must transfer ownership or delete the organization before deleting their account. https://docs.github.com/en/account-and-profile/concepts/account-management
- Not confirmed: the product message when someone tries to remove the last owner.

### Audit
- Entries name the actor, the affected user and the action. https://docs.github.com/en/organizations/keeping-your-organization-secure/managing-security-settings-for-your-organization/reviewing-the-audit-log-for-your-organization
- `org.update_member` records `old_permission` and `permission` for owner and member changes. https://docs.github.com/en/organizations/keeping-your-organization-secure/managing-security-settings-for-your-organization/audit-log-events-for-your-organization

## Patterns

1. A small top tier controls who holds roles. Stripe, Google Workspace, Cloudflare, GitHub. Zendesk and Stripe also allow delegated role managers.
2. Money and account deletion sit with one owner or root identity. Stripe, AWS, Zendesk. GitHub owners share deletion, and Cloudflare Super Administrators share billing.
3. Keep at least two top admins. Google, Cloudflare, Salesforce, GitHub. Google Cloud caps emergency users at five.
4. Daily work uses a lower role or separate account. Google Workspace, Google Cloud, AWS. Least privilege advice also appears at Stripe and GitHub.
5. A role is paired with a resource scope. Stripe accounts, Google organizational units and resources, AWS accounts, Cloudflare domains, Zendesk groups, GitHub repositories, Salesforce records.
6. The server applies the scope to what users read. Zendesk tickets, Salesforce lists, reports and search, GitHub search. We did not confirm list filtering elsewhere.
7. Self-edit of one's own role is limited. Google Workspace blocks self-removal, and Zendesk agents and GitHub owners cannot change their own role. We found no block of it at Google Cloud.
8. Role changes are logged with an actor and a time. Stripe, Google Workspace, Google Cloud, AWS, Cloudflare, Salesforce, Zendesk, GitHub. Explicit old and new values are confirmed only at GitHub and Zendesk.
