/**
 * /crm/home — the CRM dashboard (AH-5, task 5136; AH-6, task 5367;
 * `navigation_shell.md` §4.6.9a and §4.6.9b, D253).
 *
 * The route draws the CRM page itself, so the dashboard keeps the CRM app
 * bar, its rail and, on a phone, its drawer. The page shows
 * `components/CrmHome.tsx` in its canvas while the address is this route
 * (`useAppHome`). The route keeps the access gate of `/crm`.
 */
export { default } from "../page";
