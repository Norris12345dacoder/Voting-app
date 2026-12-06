-- Demo seed data for the student election app.
-- Run this after creating the MariaDB tables.

INSERT INTO voters (sid, password_hash, name, class, class_no, has_voted) VALUES
('S1001', 'pbkdf2:sha256:600000$GnoYUsBGqKV8VKbd$ad40c5b673b60e099078138d95bf20e1b8a21d83aba18a53f785ac220650ea4d', 'Amina Yusuf', '4A', '12', 1),
('S1002', 'pbkdf2:sha256:600000$GnoYUsBGqKV8VKbd$ad40c5b673b60e099078138d95bf20e1b8a21d83aba18a53f785ac220650ea4d', 'Brian Otieno', '6C', '08', 1),
('S1003', 'pbkdf2:sha256:600000$GnoYUsBGqKV8VKbd$ad40c5b673b60e099078138d95bf20e1b8a21d83aba18a53f785ac220650ea4d', 'Cynthia Wanjiku', '5B', '15', 1),
('S1004', 'pbkdf2:sha256:600000$GnoYUsBGqKV8VKbd$ad40c5b673b60e099078138d95bf20e1b8a21d83aba18a53f785ac220650ea4d', 'David Kimani', '5A', '03', 1),
('S1005', 'pbkdf2:sha256:600000$GnoYUsBGqKV8VKbd$ad40c5b673b60e099078138d95bf20e1b8a21d83aba18a53f785ac220650ea4d', 'Esther Njeri', '4C', '20', 0);

INSERT INTO election_voters (election_id, sid, has_voted)
SELECT 1, sid, has_voted FROM voters;

INSERT INTO candidates (cid, election_id, c_name, c_chair, slogan, logo_url, plan_url) VALUES
('C001', 1, 'Nadia Patel', 'Chairperson', 'A voice for every student.', 'https://via.placeholder.com/120x120?text=NP', 'https://example.com/plan/nadia'),
('C002', 1, 'Daniel Okello', 'Chairperson', 'Simple leadership, real results.', 'https://via.placeholder.com/120x120?text=DO', 'https://example.com/plan/daniel'),
('C003', 1, 'Grace Muthoni', 'Chairperson', 'Working together, achieving more.', 'https://via.placeholder.com/120x120?text=GM', 'https://example.com/plan/grace');

INSERT INTO candidate_image_slots (cid, slot_number) VALUES
('C001', 2),
('C002', 1),
('C003', 3);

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

-- Sample ballots for ranked-choice/IRV demo:
-- Round 1 first choices: C001=1, C002=1, C003=2
-- C001 transfers to C002, creating a 2-2 tie; C002 is then eliminated
-- by candidate ID tie-break, and C003 wins in round 3.
INSERT INTO ballots (ballot_id, election_id, voted_cid, timestamp, is_blank) VALUES
(1, 1, NULL, '2025-01-10 09:00:00', 0),
(2, 1, NULL, '2025-01-10 09:03:00', 0),
(3, 1, NULL, '2025-01-10 09:07:00', 0),
(4, 1, NULL, '2025-01-10 09:12:00', 0),
(5, 1, NULL, '2025-01-10 09:15:00', 1);

INSERT INTO vote_rankings (vote_id, candidate_id, `rank`) VALUES
(1, 'C001', 1),
(1, 'C002', 2),
(1, 'C003', 3),
(2, 'C002', 1),
(2, 'C003', 2),
(2, 'C001', 3),
(3, 'C003', 1),
(3, 'C001', 2),
(3, 'C002', 3),
(4, 'C003', 1),
(4, 'C002', 2),
(4, 'C001', 3);
