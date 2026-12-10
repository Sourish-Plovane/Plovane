// Supabase project the beta form writes to.
// Both values are meant to be public: the publishable (anon) key can only
// insert into beta_applications, because row level security allows nothing
// else (see supabase/beta_applications.sql). Never put the service_role or
// secret key here.
// While either value is empty, the page keeps the form hidden and shows
// "The beta opens soon."
window.PLOVANE_SUPABASE = {
  url: '', // Project URL, e.g. https://abcdefghijkl.supabase.co
  key: '', // Publishable key (sb_publishable_...) or the legacy anon key
};
