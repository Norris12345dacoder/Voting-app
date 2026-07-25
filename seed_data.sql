-- Demo seed data for the student election app.
-- Run this after creating the MariaDB tables.

INSERT INTO voters (sid, password_hash, name, class, class_no, has_voted) VALUES
('S1001', 'pbkdf2:sha256:600000$GnoYUsBGqKV8VKbd$ad40c5b673b60e099078138d95bf20e1b8a21d83aba18a53f785ac220650ea4d', 'Amina Yusuf', '4A', '12', 0),
('S1002', 'pbkdf2:sha256:600000$GnoYUsBGqKV8VKbd$ad40c5b673b60e099078138d95bf20e1b8a21d83aba18a53f785ac220650ea4d', 'Brian Otieno', '6C', '08', 0),
('S1003', 'pbkdf2:sha256:600000$GnoYUsBGqKV8VKbd$ad40c5b673b60e099078138d95bf20e1b8a21d83aba18a53f785ac220650ea4d', 'Cynthia Wanjiku', '5B', '15', 0);

INSERT INTO candidates (cid, c_name, c_chair, slogan, logo_url, plan_url) VALUES
('C001', 'Nadia Patel', 'Chairperson', 'A voice for every student.', 'https://via.placeholder.com/120x120?text=NP', 'https://example.com/plan/nadia'),
('C002', 'Daniel Okello', 'Chairperson', 'Simple leadership, real results.', 'https://via.placeholder.com/120x120?text=DO', 'https://example.com/plan/daniel'),
('C003', 'Grace Muthoni', 'Chairperson', 'Working together, achieving more.', 'https://via.placeholder.com/120x120?text=GM', 'https://example.com/plan/grace');

INSERT INTO committee_members (cid, student_name, role) VALUES
('C001', 'Ibrahim Ali', 'Secretary'),
('C001', 'Lydia Mwangi', 'Treasurer'),
('C002', 'Peter Njoroge', 'Secretary'),
('C002', 'Faith Achieng', 'Treasurer'),
('C003', 'Kevin Otieno', 'Secretary'),
('C003', 'Mary Atieno', 'Treasurer');

INSERT INTO chair_academics (cid, subject, score) VALUES
('C001', 'Mathematics', 'A'),
('C001', 'English', 'A-'),
('C002', 'Mathematics', 'B+'),
('C002', 'Science', 'A'),
('C003', 'English', 'A'),
('C003', 'Social Studies', 'A-');

INSERT INTO chair_achievement (cid, achievement) VALUES
('C001', 'Led the class debate team to a regional win.'),
('C001', 'Organized a successful school clean-up week.'),
('C002', 'Represented the school in a science fair.'),
('C002', 'Coordinated peer tutoring for junior students.'),
('C003', 'Won the inter-house leadership award.'),
('C003', 'Managed the student welfare committee project.');

INSERT INTO admins (username, password_hash) VALUES
('admin', 'pbkdf2:sha256:600000$XolNEfE7dWsF2XmZ$d460a8b04f7c95f3b4d408ded2df9d86f61e4724fa5428455040da856c245f34');

INSERT INTO election_settings (id, voting_open) VALUES
(1, 1);
