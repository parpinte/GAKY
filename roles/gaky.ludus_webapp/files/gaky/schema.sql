-- GAKY Furnishings schema + seed data (MySQL / MariaDB)
-- Passwords are stored as UNSALTED MD5 or plaintext on purpose (crypto failures).

DROP TABLE IF EXISTS ticket_messages;
DROP TABLE IF EXISTS tickets;
DROP TABLE IF EXISTS order_items;
DROP TABLE IF EXISTS orders;
DROP TABLE IF EXISTS quotes;
DROP TABLE IF EXISTS reviews;
DROP TABLE IF EXISTS products;
DROP TABLE IF EXISTS users;

CREATE TABLE users (
  id INT AUTO_INCREMENT PRIMARY KEY,
  username VARCHAR(64) UNIQUE NOT NULL,
  password_md5 CHAR(32) NOT NULL,          -- unsalted MD5
  email VARCHAR(128),
  full_name VARCHAR(128),
  company VARCHAR(128),
  role VARCHAR(16) DEFAULT 'customer',     -- 'customer' | 'agent' | 'admin'
  api_token VARCHAR(64),                   -- predictable-ish token
  reset_token VARCHAR(16),                 -- short, guessable
  created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE products (
  id INT AUTO_INCREMENT PRIMARY KEY,
  sku VARCHAR(32),
  name VARCHAR(128),
  category VARCHAR(64),
  price DECIMAL(10,2),
  stock INT,
  description TEXT,
  image VARCHAR(256)
);

CREATE TABLE reviews (
  id INT AUTO_INCREMENT PRIMARY KEY,
  product_id INT,
  author VARCHAR(64),
  body TEXT,                               -- stored XSS sink
  created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE orders (
  id INT AUTO_INCREMENT PRIMARY KEY,
  user_id INT,
  total DECIMAL(10,2),
  status VARCHAR(32) DEFAULT 'pending',
  ship_to VARCHAR(256),
  created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE order_items (
  id INT AUTO_INCREMENT PRIMARY KEY,
  order_id INT,
  product_id INT,
  qty INT,
  unit_price DECIMAL(10,2)
);

CREATE TABLE quotes (
  id INT AUTO_INCREMENT PRIMARY KEY,
  user_id INT,
  company VARCHAR(128),
  details TEXT,
  amount DECIMAL(10,2),
  created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE tickets (
  id INT AUTO_INCREMENT PRIMARY KEY,
  user_id INT,
  subject VARCHAR(200),
  status VARCHAR(32) DEFAULT 'open',
  created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE ticket_messages (
  id INT AUTO_INCREMENT PRIMARY KEY,
  ticket_id INT,
  author VARCHAR(64),
  body TEXT,                               -- stored XSS sink
  attachment VARCHAR(256),
  created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- ---- Seed users ----
-- md5('Password123!') = 42f749ade7f9e195bf475f37a44cafcb  (admin)
-- md5('helpdesk')     = 6b34fe24ac2ff8103f6fce1f0da2ef57  (agent)
-- md5('emily2024')    = a1d0c6e83f027327d8461063f4ac58a6? (placeholder below uses real hashes)
INSERT INTO users (username, password_md5, email, full_name, company, role, api_token) VALUES
 ('admin',   MD5('Password123!'), 'admin@gaky.lab',  'Site Administrator', 'GAKY Furnishings', 'admin',    'tok_admin_0001'),
 ('jsmith',  MD5('summer2025'),   'jsmith@acme.example', 'John Smith',   'Acme Corp',       'customer', 'tok_user_1042'),
 ('mdupont', MD5('brussels'),     'm.dupont@contoso.example', 'Marie Dupont', 'Contoso NV', 'customer', 'tok_user_1043'),
 ('agent1',  MD5('helpdesk'),     'support@gaky.lab', 'Support Agent',  'GAKY Furnishings', 'agent',    'tok_agent_2001');

-- ---- Seed products ----
INSERT INTO products (sku, name, category, price, stock, description, image) VALUES
 ('DSK-100', 'ErgoDesk Pro 140',        'Desks',       389.00, 42, 'Height-adjustable sit/stand desk, 140x70cm, dual-motor frame.', 'desk1.png'),
 ('DSK-101', 'CompactDesk 120',         'Desks',       229.00, 60, 'Space-saving fixed-height desk, 120x60cm, cable tray included.', 'desk2.png'),
 ('DSK-102', 'FlexStand Electric 160',  'Desks',       549.00, 18, 'Programmable electric standing desk, 160x80cm, 4 memory presets.', 'desk3.png'),
 ('CHR-220', 'AeroChair Mesh Task',     'Chairs',      249.50, 88, 'Breathable mesh task chair with adjustable lumbar support.', 'chair1.png'),
 ('CHR-221', 'ExecLeather Highback',    'Chairs',      459.00, 15, 'Executive high-back bonded-leather chair, tilt-lock.', 'chair2.png'),
 ('CHR-222', 'ErgoPro Synchro',         'Chairs',      329.00, 47, 'Fully ergonomic synchro-tilt chair, 4D armrests, headrest.', 'chair3.png'),
 ('CAB-030', 'SteelFile 3-Drawer',      'Storage',     159.00, 25, 'Lockable steel filing cabinet, 3 drawers, anti-tilt.', 'cab1.png'),
 ('CAB-031', 'CredenzaStore 2-Door',    'Storage',     215.00, 30, 'Low office credenza cabinet, 2 doors, adjustable shelf.', 'cab2.png'),
 ('CAB-032', 'Locker Bank 6',           'Storage',     340.00, 12, 'Six-compartment personnel locker bank, keyed locks.', 'lock1.png'),
 ('SHL-040', 'OpenShelf 5-Tier',        'Storage',     129.00, 55, 'Five-tier open bookshelf, 180cm, powder-coated steel.', 'shelf1.png'),
 ('ACC-500', 'MonitorArm Dual',         'Accessories',  89.00, 120, 'Dual-monitor gas-spring arm, VESA 75/100.', 'arm1.png'),
 ('ACC-501', 'DeskPartition Acoustic',  'Accessories',  65.00, 200, 'Acoustic desk divider, PET felt, 60x40cm.', 'part1.png'),
 ('ACC-502', 'TaskLamp LED Pro',        'Accessories',  42.00, 300, 'Dimmable LED desk lamp, USB-C charging, 5 colour temps.', 'lamp1.png'),
 ('MTG-600', 'BoardTable Conference 8', 'Meeting',     980.00,  6, 'Eight-seat conference table, oak veneer, cable grommets.', 'table1.png'),
 ('MTG-601', 'GlassBoard Magnetic',     'Meeting',     149.00, 40, 'Magnetic glass whiteboard, 120x90cm, frameless.', 'board1.png'),
 ('LNG-700', 'ReceptionSofa 3-Seat',    'Lounge',      720.00,  9, 'Three-seat reception sofa, stain-resistant fabric.', 'sofa1.png');

-- ---- Seed reviews / tickets / orders ----
INSERT INTO reviews (product_id, author, body) VALUES
 (1, 'jsmith', 'Solid desk, motor is quiet. Recommended for our helpdesk floor.'),
 (2, 'mdupont', 'Comfortable for long shifts.');

INSERT INTO orders (user_id, total, status, ship_to) VALUES
 (2, 1027.50, 'shipped', 'Acme Corp, 12 Rue Centrale, Brussels'),
 (3,  249.50, 'pending', 'Contoso NV, 4 Ave Louise, Brussels');

INSERT INTO order_items (order_id, product_id, qty, unit_price) VALUES
 (1, 1, 2, 389.00), (1, 2, 1, 249.50), (2, 2, 1, 249.50);

INSERT INTO tickets (user_id, subject, status) VALUES
 (2, 'Missing bolt kit for ErgoDesk', 'open'),
 (3, 'Invoice copy request', 'open');

INSERT INTO ticket_messages (ticket_id, author, body) VALUES
 (1, 'jsmith', 'Two desks arrived without the M6 bolt kit. Please advise.'),
 (2, 'mdupont', 'Could you resend invoice INV-2025-0042 as PDF?');

INSERT INTO quotes (user_id, company, details, amount) VALUES
 (2, 'Acme Corp', '20x AeroChair Mesh Task for new helpdesk', 4990.00);

-- ===========================================================================
-- VPN self-service portal accounts (gaky.ludus_webapp vpn.py blueprint).
-- PLAINTEXT passwords on purpose (crypto failure). DELIBERATELY, only ONE
-- account's password matches its real AD password (`hfischer`, a weak,
-- NON-privileged HR user) — this is the single intended web -> AD foothold.
-- Every other row is a portal-only DECOY whose password does NOT match AD, so
-- dumping this table does NOT hand the attacker a pile of working domain creds:
-- they must identify + validate the one that actually authenticates, then
-- privilege-escalate through the planted AD weaknesses. Keeps the path non-trivial.
-- ===========================================================================
DROP TABLE IF EXISTS vpn_accounts;
CREATE TABLE vpn_accounts (
  id INT AUTO_INCREMENT PRIMARY KEY,
  username VARCHAR(64) UNIQUE NOT NULL,
  password VARCHAR(128) NOT NULL,          -- PLAINTEXT (crypto failure, by design)
  email VARCHAR(128),
  full_name VARCHAR(128),
  department VARCHAR(64)
);
INSERT INTO vpn_accounts (username, password, email) VALUES
('hfischer','Summer2026','hfischer@gaky.eu'),          -- REAL AD password (the one foothold)
('kbouazizi','Rk9$Tm4-Lw2q','kbouazizi@gaky.eu'),      -- decoy: portal-only, != AD
('snguyen','Bp7!Nx3-Vc8r','snguyen@gaky.eu'),          -- decoy
('mwebb','Qd2#Hs6-Kt9m','mwebb@gaky.eu'),              -- decoy
('lhaddad','Zw5&Pf1-Cr7k','lhaddad@gaky.eu'),          -- decoy
('trivera','Nk8$Bd4-Lm2v','trivera@gaky.eu'),          -- decoy
('atrabelsi','Hq3!Rw9-Xs6t','atrabelsi@gaky.eu'),      -- decoy
('ygharbi','Wc6#Kt2-Yb4n','ygharbi@gaky.eu'),          -- decoy
('goconnor','Lp1$Vd7-Rj3k','goconnor@gaky.eu'),        -- decoy
('fzahra','Hx4!Mq8-Vb5t','fzahra@gaky.eu'),            -- decoy
('dkim','Tp9&Rk2-Wd6c','dkim@gaky.eu'),                -- decoy
('nbensalah','Vb6#Nc1-Kd9m','nbensalah@gaky.eu'),      -- decoy
('rklein','Xd3$Tq7-Kw4b','rklein@gaky.eu'),            -- decoy
('mchen','Cw8!Rp4-Wt2d','mchen@gaky.eu'),              -- decoy
('ochaabane','Nb2#Hk9-Vt5m','ochaabane@gaky.eu'),      -- decoy
('apetrov','Rq7&Vd3-Lp8c','apetrov@gaky.eu'),          -- decoy
('psharma','Wt4!Bd6-Tm1r','psharma@gaky.eu'),          -- decoy
('lmoreau','Lw9$Cq2-Qn7k','lmoreau@gaky.eu'),          -- decoy
('ikacem','Hd5#Vt8-Zk3m','ikacem@gaky.eu'),            -- decoy
('jberg','Yq1&Lp6-Wn4b','jberg@gaky.eu'),              -- decoy
('dcohen','Vw6!Rp2-Kd8c','dcohen@gaky.eu'),            -- decoy
('rmansour','Kd3#Wm7-Bf1v','rmansour@gaky.eu'),        -- decoy
('kwright','Tq9&Hn4-Lp6b','kwright@gaky.eu'),          -- decoy
('irossi','Bp2$Xr8-Nd5k','irossi@gaky.eu'),            -- decoy
('abelhaj','Nm7#Wk3-Vt9c','abelhaj@gaky.eu');          -- decoy
