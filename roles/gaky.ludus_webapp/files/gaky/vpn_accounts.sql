-- Standalone loader for the VPN self-service portal accounts.
-- Safe to run against a RUNNING gaky DB: only (re)creates vpn_accounts,
-- leaves every other table untouched. PLAINTEXT passwords on purpose
-- (mirrors /etc/openvpn/credentials; VPN password == AD password).
DROP TABLE IF EXISTS vpn_accounts;
CREATE TABLE vpn_accounts (
  id INT AUTO_INCREMENT PRIMARY KEY,
  username VARCHAR(64) UNIQUE NOT NULL,
  password VARCHAR(128) NOT NULL,
  email VARCHAR(128),
  full_name VARCHAR(128),
  department VARCHAR(64)
);
INSERT INTO vpn_accounts (username, password, email) VALUES
('kbouazizi','Jq4$Rm8_Lp2v','kbouazizi@gaky.eu'),
('snguyen','Tz9!Wb3xKe6r','snguyen@gaky.eu'),
('mwebb','Vn2#Hs7qUa4m','mwebb@gaky.eu'),
('lhaddad','Gk8&Pd5zTr1w','lhaddad@gaky.eu'),
('trivera','Bf3$Nc9yLm7k','trivera@gaky.eu'),
('atrabelsi','Hd6!Rq2vXo8p','atrabelsi@gaky.eu'),
('hfischer','Summer2026','hfischer@gaky.eu'),
('ygharbi','Wm4#Kt7bYs2n','ygharbi@gaky.eu'),
('goconnor','Zp9$Lc3xRj6d','goconnor@gaky.eu'),
('fzahra','Qs2!Vb8mHn5t','fzahra@gaky.eu'),
('dkim','Rk7&Wd4zPl9c','dkim@gaky.eu'),
('nbensalah','Password1','nbensalah@gaky.eu'),
('rklein','Xn3$Tq6vKm8b','rklein@gaky.eu'),
('mchen','Lp5!Rc9yWs2d','mchen@gaky.eu'),
('ochaabane','Hb8#Nk4xVt6m','ochaabane@gaky.eu'),
('apetrov','Vd2&Rq7zLp9c','apetrov@gaky.eu'),
('psharma','Tm6!Wb3xKn8r','psharma@gaky.eu'),
('lmoreau','gaky123','lmoreau@gaky.eu'),
('ikacem','Zk9$Ht4vRm2p','ikacem@gaky.eu'),
('jberg','Qn5#Lc8yWt6b','jberg@gaky.eu'),
('dcohen','Rp3!Vd7xKm9c','dcohen@gaky.eu'),
('rmansour','Welcome1','rmansour@gaky.eu'),
('kwright','Hn6&Tq2zLp8b','kwright@gaky.eu'),
('irossi','P@ssw0rd','irossi@gaky.eu'),
('abelhaj','Wk4$Rc9yNm6t','abelhaj@gaky.eu');
