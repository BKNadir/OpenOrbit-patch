"""Shop: a pass bought for the running period leaves the shop (fork, user request 2026-12-19: the Battle Pass stayed listed after it was
bought). Battle Pass (purchased in the running period), Gold / Extra Gold Pass (this season's), event VIP badges held, and the packages
made of these passes; a pass of a period that ended comes back."""
import os, sys, tempfile, unittest
from types import SimpleNamespace as NS

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'server'))
if not os.environ.get('OO_SAVE_DIR'):
    _T = tempfile.mkdtemp(prefix='oo_sp_')
    os.environ['OO_SAVE_DIR'], os.environ['OO_LOG_DIR'] = os.path.join(_T, 'save'), os.path.join(_T, 'logs')
import shop as SH     # noqa: E402


def shop(d=None, res=None, active=True, packages=None, deluxe=-1):
    s = SH.Shop.__new__(SH.Shop)
    d = d if d is not None else {}
    s.p = NS(d=d, resource=lambda loot: (res or {}).get(loot, 0))
    bp = NS(active=lambda: active, st=d.setdefault('battle_pass', {}))
    s.tickets = (None, bp, NS(deluxe_day=lambda: deluxe))
    s.contents = lambda loot, n: (packages or {}).get(loot)
    return s


class Passes(unittest.TestCase):
    def test_battle_pass(self):
        s = shop()
        self.assertFalse(s.owned_unique('resource_battle-pass'))
        s.p.d['battle_pass']['purchased'] = True
        self.assertTrue(s.owned_unique('resource_battle-pass'))                  # bought: no longer listed
        self.assertFalse(shop({'battle_pass': {'purchased': True}}, active=False).owned_unique('resource_battle-pass'))  # no running pass

    def test_gold_pass_and_badges(self):
        s = shop({'season': {'gold': True}}, res={'resource_trinity-vip-badge': 1})
        self.assertTrue(s.owned_unique('resource_gold-pass'))
        self.assertFalse(s.owned_unique('resource_ext-gold-pass'))
        self.assertTrue(s.owned_unique('resource_trinity-vip-badge'))
        self.assertFalse(s.owned_unique('resource_voyagers-vip-badge'))
        self.assertFalse(s.owned_unique('resource_pet-fuel'))                   # other resources: always listed

    def test_packages(self):
        packs = {'package_event-deal-goldpass-premium': [('resource_gold-pass', 1), ('resource_season-pass-point', 10)],
                 'package_misc': [('resource_pet-fuel', 100)]}
        s = shop({'season': {'gold': True}}, packages=packs)
        self.assertTrue(s.pass_package_owned('package_event-deal-goldpass-premium'))
        self.assertFalse(s.pass_package_owned('package_misc'))
        s.p.d['season']['gold'] = False
        self.assertFalse(s.pass_package_owned('package_event-deal-goldpass-premium'))

    def test_time_limited_packs(self):
        packs = {'package_event-deal-month-deluxe': [('resource_monthly-deluxe', 1)]}
        self.assertFalse(shop(packages=packs).owned_unique('package_event-deal-month-deluxe'))
        on = shop(packages=packs, deluxe=3)                                       # day 4 of its 28: active
        self.assertTrue(on.owned_unique('resource_monthly-deluxe') and on.owned_unique('package_event-deal-month-deluxe'))
        self.assertTrue(shop({'return_pass': {'vip': True}}).owned_unique('resource_recall-pass-vip-badge'))
        self.assertFalse(shop({'return_pass': {}}).owned_unique('resource_recall-pass-vip-badge'))


if __name__ == '__main__':
    unittest.main()
