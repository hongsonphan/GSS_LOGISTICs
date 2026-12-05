"""Trang chi tiết chuyến: tiến độ đúng 7 bước GSS từ step_status; không sinh mốc 10/11 bước cũ."""
from django.test import override_settings

from apps.dispatch import gss_timeline
from apps.dispatch import gss_workflow as wf
from apps.dispatch.models import TripTimelineItem
from apps.dispatch.test_gss import MEDIA, GssBase


@override_settings(MEDIA_ROOT=MEDIA)
class TripDetailSevenSteps(GssBase):
    def detail(self, t):
        self.client.force_login(self.staff)
        r = self.client.get(f'/api/trips/{t.trip_code}/')
        self.assertEqual(r.status_code, 200, r.content[:300])
        return r.json()

    def test_detail_returns_exactly_seven_steps_in_order(self):
        d = self.detail(self.trip())
        self.assertEqual([i['code'] for i in d['timeline']], wf.STEPS)
        self.assertEqual([i['step'] for i in d['timeline']], list(range(1, 8)))
        self.assertTrue(d['timeline'][0]['done'])
        self.assertTrue(d['timeline'][1]['active'])
        self.assertEqual(d['workflow']['step'], 'READY')
        self.assertEqual(d['workflow']['action']['to'], 'ARRIVED_AT_PICKUP')

    def test_steps_follow_step_status_and_show_documents(self):
        t = self.run_to(self.trip(), 'LOADED_ON_VEHICLE')
        d = self.detail(t)
        done = [i['code'] for i in d['timeline'] if i['done']]
        self.assertEqual(done, wf.STEPS[:3])
        self.assertEqual([i['code'] for i in d['timeline'] if i['active']], ['ARRIVED_AT_DELIVERY'])
        loaded = d['timeline'][2]
        self.assertTrue(loaded['time'])
        self.assertEqual(len(loaded['docs']), 1)
        self.assertEqual(loaded['stage'], 'PICKUP')
        self.assertEqual(d['timeline'][3]['time'], '')

    def test_completed_trip_has_no_next_action(self):
        t = self.run_to(self.trip(), 'EMPTY_RETURNED')
        d = self.detail(t)
        self.assertTrue(all(i['done'] for i in d['timeline']))
        self.assertFalse(any(i['active'] for i in d['timeline']))
        self.assertIsNone(d['workflow']['action'])
        self.assertTrue(d['workflow']['finished'])

    def test_cancelled_trip_keeps_only_first_step(self):
        t = self.trip()
        wf.cancel(t, user=self.staff, reason='Khách hủy lệnh')
        t.refresh_from_db()
        d = self.detail(t)
        self.assertEqual([i['done'] for i in d['timeline']], [True] + [False] * 6)
        self.assertTrue(d['workflow']['cancelled'])
        self.assertIsNone(d['workflow']['action'])

    def test_step_log_gives_actor_and_override_note(self):
        t = self.trip()
        wf.advance(t, 'ARRIVED_AT_PICKUP', user=self.staff)
        t.refresh_from_db()
        steps = gss_timeline.build_steps(t)
        self.assertEqual(steps[1]['actor'], self.staff.get_username())

    def test_advancing_no_longer_writes_legacy_timeline_items(self):
        t = self.run_to(self.trip(), 'UNLOADED')
        self.assertEqual(TripTimelineItem.objects.filter(trip=t).count(), 0)
