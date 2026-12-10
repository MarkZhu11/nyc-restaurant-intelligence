// Supabase Auth settings for the browser. Both values are public by design: the publishable
// (or legacy "anon") key only identifies the project, and what it can read is decided by RLS.
// Never put the service-role / secret key here.
//
// Dashboard: Project Settings → API Keys → "Publishable key" (sb_publishable_…) or the legacy
// anon key. While the key is empty the sign-in button reads "Sign-in unavailable" and every
// helper in auth.mjs reports "signed out".
export const SUPABASE_URL = "https://imxisobtuataudxfpuyf.supabase.co";
export const SUPABASE_PUBLISHABLE_KEY = "sb_publishable_Uun2dvzHKz2ncPO3PeubRg_Jn7J5Nh7";
