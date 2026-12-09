from unittest.mock import patch

from odoo.tests import HttpCase, TransactionCase, new_test_user, tagged

# Modul faqat `web`ga bog'liq, testda product o'rnatilmagan. Daraxt base'dagi
# ierarxik model bilan tekshiriladi: res.company (_parent_store, filiallar)
# va unga ishora qiluvchi res.partner.company_id.
TREE_MODELS = "odoo.addons.web_group_tree.models.base.GROUP_TREE_MODELS"


@tagged("post_install", "-at_install")
class TestWebGroupTree(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        Company = cls.env["res.company"]
        cls.a = Company.create({"name": "WGT A"})
        cls.a1 = Company.create({"name": "WGT A1", "parent_id": cls.a.id})
        cls.a11 = Company.create({"name": "WGT A11", "parent_id": cls.a1.id})
        cls.a2 = Company.create({"name": "WGT A2", "parent_id": cls.a.id})  # bo'sh shox
        cls.b = Company.create({"name": "WGT B"})
        Partner = cls.env["res.partner"]

        def partner(name, company, color):
            return Partner.create(
                {
                    "name": name,
                    "ref": "wgt",
                    "color": color,
                    "company_id": company.id if company else False,
                }
            )

        cls.p_a = partner("P A", cls.a, 1)
        cls.p_a1 = partner("P A1 x", cls.a1, 2) | partner("P A1 y", cls.a1, 3)
        cls.p_a11 = partner("P A11", cls.a11, 4)
        cls.p_b = partner("P B", cls.b, 10)
        cls.p_none = partner("P none", False, 5)
        cls.domain = [("ref", "=", "wgt")]

    def setUp(self):
        super().setUp()
        self.startPatcher(patch(TREE_MODELS, ("res.company",)))

    def _read(self, parent=False, domain=None, **kwargs):
        # 18: web_read_group imzosi (domain, fields, groupby, ...), read_group formati
        return self.env["res.partner"].web_read_group_tree(
            domain or self.domain,
            ["color:sum"],
            ["company_id"],
            parent_id=parent and parent.id,
            **kwargs,
        )

    @staticmethod
    def _summary(groups):
        return [
            (
                g["company_id"] and g["company_id"][0],
                g["__tree"],
                g["__count"],
                g["color"],
            )
            for g in groups
        ]

    def _ids(self, group):
        # 18: guruh yozuvlarini ro'yxat o'zi `__domain` bo'yicha o'qiydi
        return self.env["res.partner"].search(group["__domain"]).ids

    def test_tree_models(self):
        self.assertEqual(self.env["base"]._group_tree_models(), ["res.company"])

    def test_top_level(self):
        res = self._read()
        self.assertEqual(res["length"], 3)
        # A va B butun shox bo'yicha sanaydi; A2 bo'sh, ko'rinmaydi;
        # kompaniyasiz yozuvlar oxirida, sarlavhasiz "direct" guruh.
        self.assertEqual(
            self._summary(res["groups"]),
            [
                (self.a.id, "node", 4, 10),
                (self.b.id, "node", 1, 10),
                (False, "direct", 1, 5),
            ],
        )
        node_a, _node_b, direct = res["groups"]
        self.assertEqual(node_a["company_id"], (self.a.id, "WGT A"))
        self.assertEqual(
            sorted(self._ids(node_a)), sorted((self.p_a | self.p_a1 | self.p_a11).ids)
        )
        self.assertEqual(self._ids(direct), self.p_none.ids)

    def test_sub_level(self):
        node_a = self._read()["groups"][0]
        # ro'yxat ochilgan guruhning keyingi darajasini shu guruh domeni bilan so'raydi
        res = self._read(parent=self.a, domain=node_a["__domain"])
        self.assertEqual(
            self._summary(res["groups"]),
            [
                (self.a1.id, "node", 3, 9),
                (self.a.id, "direct", 1, 1),
            ],
        )
        self.assertEqual(self._ids(res["groups"][1]), self.p_a.ids)
        res = self._read(parent=self.a1, domain=res["groups"][0]["__domain"])
        self.assertEqual(
            self._summary(res["groups"]),
            [
                (self.a11.id, "node", 1, 4),
                (self.a1.id, "direct", 2, 5),
            ],
        )
        self.assertEqual(sorted(self._ids(res["groups"][1])), sorted(self.p_a1.ids))

    def test_sort(self):
        def order(spec):
            return [
                g["company_id"] and g["company_id"][0]
                for g in self._read(orderby=spec)["groups"]
            ]

        # "direct" guruh har doim oxirida qoladi
        self.assertEqual(order("__count DESC"), [self.a.id, self.b.id, False])
        self.assertEqual(order("__count ASC"), [self.b.id, self.a.id, False])
        self.assertEqual(order("company_id DESC"), [self.b.id, self.a.id, False])
        # teng yig'indi (10 va 10): barqaror tartib
        self.assertEqual(order("color DESC"), [self.a.id, self.b.id, False])
        self.p_b.color = 11
        self.assertEqual(order("color DESC"), [self.b.id, self.a.id, False])

    def test_limit_offset(self):
        res = self._read(limit=1)
        self.assertEqual(res["length"], 3)
        self.assertEqual([g["company_id"][0] for g in res["groups"]], [self.a.id])
        res = self._read(limit=1, offset=1)
        self.assertEqual([g["company_id"][0] for g in res["groups"]], [self.b.id])

    def test_active_condition_sees_archived(self):
        self.p_a1[0].active = False
        self.assertEqual(
            self._summary(self._read()["groups"])[0], (self.a.id, "node", 3, 8)
        )
        res = self._read(domain=self.domain + [("active", "=", False)])
        self.assertEqual(self._summary(res["groups"]), [(self.a.id, "node", 1, 2)])

    def test_only_tree_fields(self):
        Partner = self.env["res.partner"]
        with self.assertRaises(ValueError):
            Partner.web_read_group_tree(self.domain, [], ["country_id"])
        with self.assertRaises(ValueError):
            Partner.web_read_group_tree(self.domain, [], ["company_id", "country_id"])

    def test_label_is_the_name_alone(self):
        Tag = self.env["res.partner.category"]
        child = Tag.create(
            {"name": "WGT child", "parent_id": Tag.create({"name": "WGT parent"}).id}
        )
        self.assertEqual(child.display_name, "WGT parent / WGT child")
        self.assertEqual(self.env["base"]._group_tree_label(child), "WGT child")

    def test_internal_user(self):
        user = new_test_user(
            self.env,
            "wgt.user",
            groups="base.group_user,base.group_partner_manager",
            company_id=self.a.id,
            company_ids=[(6, 0, (self.a | self.a1 | self.a11 | self.b).ids)],
        )
        res = (
            self.env["res.partner"]
            .with_user(user)
            .web_read_group_tree(
                self.domain,
                ["color:sum"],
                ["company_id"],
            )
        )
        self.assertEqual(
            self._summary(res["groups"]),
            [
                (self.a.id, "node", 4, 10),
                (self.b.id, "node", 1, 10),
                (False, "direct", 1, 5),
            ],
        )


@tagged("post_install", "-at_install")
class TestWebGroupTreeSession(HttpCase):
    def test_session_info_lists_tree_models(self):
        with patch(TREE_MODELS, ("res.company",)):
            self.authenticate("admin", "admin")
            html = self.url_open("/odoo").text
        self.assertIn('"group_tree_models": ["res.company"]', html)
