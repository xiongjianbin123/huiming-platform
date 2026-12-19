import copy
import json
import unittest
from uuid import uuid4

import test_manufacturing_routes as fixtures
from app.manufacturing.store import connection


class RouteReviewIndependenceTests(unittest.TestCase):
    def setUp(self):
        self.f = fixtures.ProductRouteTests(); self.f.setUp()
        self.c = self.f.client; self.user = self.f.user

    def tearDown(self): self.f.tearDown()

    def read(self, version): return self.c.get(f"/m/route-versions/{version['id']}")

    def pending(self):
        version, _ = self.f.create()
        response, _ = self.f.action(version, 'submit')
        self.assertEqual(response.status_code, 200)
        return response.json()

    def rows(self):
        with connection() as db:
            return {table: [tuple(r) for r in db.execute(f'SELECT * FROM {table} ORDER BY id')]
                    for table in ('route_versions', 'route_revisions', 'route_actions', 'audit')}

    def edit(self, version, actor):
        self.user.username = actor
        content = copy.deepcopy(version['content']); content.pop('document_snapshots', None)
        content['configuration'] += ' / ' + actor
        response = self.c.post(f"/m/route-versions/{version['id']}/revisions", json={
            'request_id': str(uuid4()), 'revision': version['revision'], 'content': content,
            'evidence': '隔离合成修订，非正式生产资料'})
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()

    def test_creator_cannot_approve_and_denial_has_no_writes(self):
        version = self.pending(); before = self.rows()
        self.assertFalse(version['review_eligibility']['can_approve'])
        self.assertEqual(version['review_participants'], ['synthetic-author'])
        response, _ = self.f.action(version, 'approve')
        self.assertEqual(response.status_code, 409); self.assertIn('独立核验', response.json()['detail'])
        self.assertEqual(response.headers['cache-control'], 'no-store')
        self.assertEqual(self.rows(), before)

    def test_all_editors_and_submitter_are_excluded_but_independent_account_can_approve(self):
        version, _ = self.f.create(); version = self.edit(version, 'coauthor')
        self.user.username = 'submitter'; response, _ = self.f.action(version, 'submit'); version = response.json()
        self.assertEqual(version['review_participants'], ['coauthor', 'submitter', 'synthetic-author'])
        before = self.rows()
        for account in version['review_participants']:
            self.user.username = account
            self.assertFalse(self.read(version).json()['review_eligibility']['can_approve'])
            response, _ = self.f.action(version, 'approve'); self.assertEqual(response.status_code, 409)
            self.assertEqual(self.rows(), before)
        self.user.username = 'independent-reviewer'
        self.assertTrue(self.read(version).json()['review_eligibility']['can_approve'])
        response, _ = self.f.action(version, 'approve'); self.assertEqual(response.status_code, 200, response.text)
        reviewed = response.json(); self.assertEqual(reviewed['status'], 'reviewed')
        unit = self.f.unit(); response, _ = self.f.bind(unit, reviewed); self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()['route']['snapshot']['approval']['actor'], 'independent-reviewer')

    def test_rejection_resubmission_keeps_previous_participants(self):
        version = self.pending(); self.user.username = 'return-reviewer'
        response, _ = self.f.action(version, 'reject'); version = self.edit(response.json(), 'second-editor')
        self.user.username = 'second-submitter'; response, _ = self.f.action(version, 'submit'); version = response.json()
        for account in ('synthetic-author', 'second-editor', 'second-submitter'):
            self.user.username = account; response, _ = self.f.action(version, 'approve')
            self.assertEqual(response.status_code, 409)
        # Returning a draft alone does not make an independent reviewer its author.
        self.user.username = 'return-reviewer'; response, _ = self.f.action(version, 'approve')
        self.assertEqual(response.status_code, 200, response.text)

    def test_account_identity_is_username_and_not_display_name(self):
        version = self.pending(); self.user.display_name = '同名员工'
        response, _ = self.f.action(version, 'approve'); self.assertEqual(response.status_code, 409)
        self.user.username = 'other-account'; self.user.display_name = '同名员工'
        response, _ = self.f.action(version, 'approve'); self.assertEqual(response.status_code, 200)

    def test_replay_keeps_original_review_actor_and_rejects_other_actor_or_changed_payload(self):
        version = self.pending(); self.user.username = 'independent-reviewer'
        response, body = self.f.action(version, 'approve'); self.assertEqual(response.status_code, 200)
        before = self.rows(); path = f"/m/route-versions/{version['id']}/actions"
        replay = self.c.post(path, json=body); self.assertEqual(replay.status_code, 200)
        self.assertEqual(replay.json()['actions'][-1]['actor'], 'independent-reviewer'); self.assertEqual(self.rows(), before)
        self.assertEqual(self.c.post(path, json=body | {'evidence': '改变核验依据不能重用请求编号'}).status_code, 409)
        self.user.username = 'other-reviewer'; self.assertEqual(self.c.post(path, json=body).status_code, 409)
        self.assertEqual(self.rows(), before)

    def test_changed_content_with_old_hash_is_unreadable_and_cannot_approve(self):
        version = self.pending(); self.user.username = 'independent-reviewer'
        with connection() as db:
            row = db.execute('SELECT * FROM route_revisions WHERE version_id=? ORDER BY id DESC', (version['id'],)).fetchone()
            content = json.loads(row['content']); content['firmware_version'] = 'CORRUPTED-CHANGED-FW'
            db.execute('UPDATE route_revisions SET content=? WHERE id=?', (json.dumps(content), row['id']))
        before = self.rows()
        for response in (self.read(version), self.f.action(version, 'approve')[0]):
            self.assertEqual(response.status_code, 503); self.assertEqual(response.headers['cache-control'], 'no-store')
        self.assertEqual(self.rows(), before)

    def test_missing_bad_or_old_revision_evidence_never_reuses_the_latest_valid_content(self):
        version, _ = self.f.create(); version = self.edit(version, 'coauthor')
        self.user.username = 'submitter'; response, _ = self.f.action(version, 'submit'); version = response.json()
        self.user.username = 'independent-reviewer'
        with connection() as db:
            original = dict(db.execute('SELECT * FROM route_revisions WHERE version_id=? ORDER BY id LIMIT 1', (version['id'],)).fetchone())
            submit = dict(db.execute("SELECT * FROM route_actions WHERE version_id=? AND action='submit'", (version['id'],)).fetchone())
        for field, value in [('content', '['), ('content', '[]'), ('actor', ''), ('content_sha256', 'wrong')]:
            with self.subTest(field=field, value=value):
                with connection() as db: db.execute(f'UPDATE route_revisions SET {field}=? WHERE id=?', (value, original['id']))
                self.assertEqual(self.read(version).status_code, 503)
                self.assertEqual(self.f.action(version, 'approve')[0].status_code, 503)
                with connection() as db: db.execute(f'UPDATE route_revisions SET {field}=? WHERE id=?', (original[field], original['id']))
        for value in ('[]', '{', json.dumps({'action': 'approve'})):
            with connection() as db: db.execute('UPDATE route_actions SET payload=? WHERE id=?', (value, submit['id']))
            self.assertEqual(self.read(version).status_code, 503)
            with connection() as db: db.execute('UPDATE route_actions SET payload=? WHERE id=?', (submit['payload'], submit['id']))
        with connection() as db: db.execute('DELETE FROM route_revisions WHERE version_id=?', (version['id'],))
        self.assertEqual(self.read(version).status_code, 503)

    def test_permissions_and_private_errors_are_no_store(self):
        version = self.pending(); self.user.username = 'independent-reviewer'; self.user.is_admin = False
        self.assertEqual(self.read(version).status_code, 403)
        response, _ = self.f.action(version, 'approve'); self.assertEqual(response.status_code, 403)
        for path, status in [('/m/route-versions', 200), (f"/m/route-versions/{version['id']}", 403), ('/m/route-versions/999', 404)]:
            response = self.c.get(path); self.assertEqual(response.status_code, status); self.assertEqual(response.headers['cache-control'], 'no-store')
        self.f.app.dependency_overrides.clear()
        for path in ('/m/route-versions', f"/m/route-versions/{version['id']}"):
            response = self.c.get(path); self.assertEqual(response.status_code, 401); self.assertEqual(response.headers['cache-control'], 'no-store')

    def test_missing_original_revision_cannot_be_recreated_through_idempotent_create(self):
        version, original_body = self.f.create()
        with connection() as db: db.execute('DELETE FROM route_revisions WHERE version_id=?', (version['id'],))
        before = self.rows()
        response = self.c.post('/m/route-versions', json=original_body)
        self.assertEqual(response.status_code, 503); self.assertEqual(response.headers['cache-control'], 'no-store')
        self.assertEqual(self.rows(), before)

    def test_legacy_self_review_or_missing_approval_is_retained_but_cannot_bind_new_units(self):
        version = self.f.approved(); unit = self.f.unit()
        with connection() as db:
            original = dict(db.execute("SELECT * FROM route_actions WHERE version_id=? AND action='approve'", (version['id'],)).fetchone())
            db.execute('UPDATE route_actions SET actor=? WHERE id=?', (version['created_by'], original['id']))
        before = self.rows(); detail = self.read(version).json()
        self.assertEqual(detail['status'], 'reviewed'); self.assertFalse(detail['review_eligibility']['independent_approval'])
        response, _ = self.f.bind(unit, version); self.assertEqual(response.status_code, 409)
        self.assertEqual(response.headers['cache-control'], 'no-store'); self.assertEqual(self.rows(), before)
        with connection() as db: db.execute('DELETE FROM route_actions WHERE id=?', (original['id'],))
        response, _ = self.f.bind(unit, version); self.assertEqual(response.status_code, 409)
        with connection() as db: self.assertEqual(db.execute('SELECT COUNT(*) FROM unit_routes').fetchone()[0], 0)


if __name__ == '__main__': unittest.main()
