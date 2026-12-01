// GAKY de-fingerprinting — points Firefox at mozilla.cfg (enterprise autoconfig).
// Installed to: C:\Program Files\Mozilla Firefox\defaults\pref\autoconfig.js
// Applies to every profile and survives profile recreation (GHOSTS makes a fresh profile
// per browse). Only takes effect at browser STARTUP.
pref("general.config.filename", "mozilla.cfg");
pref("general.config.obscure_value", 0);
