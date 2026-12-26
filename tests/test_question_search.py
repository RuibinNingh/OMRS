"""搜题匹配：符号写法等价、空格拆词、相关度排序与零命中放宽。"""
import shutil
import tempfile
import unittest

from omrs.agent.tools import read
from omrs.agent.tools.common import search_text, split_terms
from omrs.creation import create_question  # noqa: E402


class SearchTextTests(unittest.TestCase):
    def test_equivalent_notations_share_one_form(self):
        for forms in (
            ("√3", r"\sqrt{3}", r"$\sqrt 3$"), ("1/2", r"\frac{1}{2}", r"\dfrac{1}{2}", r"\frac12"),
            ("√3/2", r"\frac{\sqrt{3}}{2}"), ("(x+1)/2", r"\frac{x+1}{2}"), ("√(x+1)", r"\sqrt{x+1}"),
            ("x²", "x^2", "x^{2}"), ("a¹⁰", "a^{10}"), ("H₂O", "H_2O", "H2O", r"\mathrm{H_2O}"),
            ("SO₄²⁻", "SO_4^{2-}", "SO4 2-"), ("Na⁺", "Na^+", "Na^{+}", "Na+"), ("x⁻¹", "x^{-1}"), ("△ABC", r"\triangle ABC"), ("∠A", r"\angle A"), ("90°", r"90^\circ", r"90^{\circ}"),
            ("≥", r"\ge", r"\geq", r"\geqslant", "⩾"), ("≤", r"\le", r"\leqslant"), ("π/6", r"\frac{\pi}{6}"),
            ("a·b", r"a\cdot b"), ("2×3", r"2\times 3"), ("sin2x", r"\sin 2x"), ("(1,2)", r"\left(1,2\right)", "（1，2）"),
        ):
            self.assertEqual(len({search_text(form) for form in forms}), 1, [search_text(form) for form in forms])

    def test_different_meanings_stay_apart(self):
        self.assertNotEqual(search_text("x^2"), search_text("x2"))
        self.assertNotIn(search_text("≥"), search_text(r"\triangle \angle \leq"))
        self.assertNotEqual(search_text(r"\frac{x+1}{2}"), search_text("x+1/2"))

    def test_malformed_input_is_safe(self):
        for text in (None, "", "\\", r"\frac{1", r"\sqrt", "{" * 500, r"\frac{" * 200 + "1" + "}{2}" * 200):
            self.assertIsInstance(search_text(text), str)

    def test_only_plain_phrases_are_split(self):
        self.assertEqual(split_terms("二次函数 最值"), ["二次函数", "最值"])
        self.assertEqual(split_terms("二次函数、最值"), ["二次函数", "最值"])
        for text in ("二次函数", "x + 1", r"\sin 2x", "$a b$", "f(x) = 0", ""):
            self.assertEqual(split_terms(text), [])


class SearchQuestionsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.vault = tempfile.mkdtemp(prefix="omrs-search-")
        for category, question, answer in (
            ("函数", "求二次函数 $y=x^{2}$ 在区间上的最值", "略"),                      # 函数1
            ("函数", "二次函数的图像", "略"),                                          # 函数2
            ("函数", "化简", r"结果为 $\frac{\sqrt{3}}{2}$，与最值无关"),               # 函数3
            ("几何", r"已知 $\triangle ABC$，$\angle A=90^\circ$", "略"),              # 几何1
        ):
            create_question(cls.vault, "数学", category, 5, question_text=question, answer_text=answer)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.vault, ignore_errors=True)

    def search(self, *keywords, **args):
        return read.search_questions({"vault": self.vault}, {"keywords": list(keywords), **args})["result"]

    def uids(self, *keywords, **args):
        return [item["uid"] for item in self.search(*keywords, **args)["items"]]

    def test_spaced_phrase_requires_every_term(self):
        result = self.search("二次函数 最值")
        self.assertEqual([item["uid"] for item in result["items"]], ["函数1"])
        self.assertFalse(result["relaxed"])
        self.assertIn("**二次函数**", result["items"][0]["snippet"])
        self.assertEqual(result["items"][0]["matched"], ["二次函数 最值"])

    def test_notation_independent_hits(self):
        self.assertEqual(self.uids("√3/2"), ["函数3"])
        self.assertEqual(self.uids("x²"), ["函数1"])
        self.assertEqual(self.uids("△ABC"), ["几何1"])
        self.assertEqual(self.uids("90°"), ["几何1"])

    def test_relevance_order_and_explicit_sort(self):
        # 命中两个词的在前；只命中一个词时，题目里的排在答案里的前面。
        self.assertEqual(self.uids("二次函数", "最值"), ["函数1", "函数2", "函数3"])
        self.assertEqual(self.uids("最值"), ["函数1", "函数3"])
        self.assertEqual(self.uids("二次函数", "最值", sort=[{"field": "uid", "direction": "desc"}]),
                         ["函数3", "函数2", "函数1"])
        self.assertEqual(self.uids("二次函数", "最值", match="all"), ["函数1"])

    def test_relaxes_only_when_nothing_matches_and_says_so(self):
        result = self.search("二次函数", "椭圆", match="all")
        self.assertTrue(result["relaxed"])
        self.assertEqual([item["uid"] for item in result["items"]], ["函数1", "函数2"])
        self.assertEqual(result["items"][0]["matched"], ["二次函数"])
        result = self.search("椭圆 二次函数")
        self.assertTrue(result["relaxed"])
        for keywords in (("椭圆",), ("椭圆 双曲线",), ("椭圆", "双曲线")):
            result = self.search(*keywords)
            self.assertEqual((result["total"], result["relaxed"]), (0, False))
        # 放宽只针对关键词，不越过其它筛选。
        self.assertEqual(self.uids("二次函数", "椭圆", match="all", category="几何"), [])

    def test_no_keywords_keeps_default_shape(self):
        result = self.search()
        self.assertEqual((result["total"], result["relaxed"], result["image_only"]), (4, False, 0))
        self.assertNotIn("matched", result["items"][0])
        self.assertEqual(result["items"][0]["image_count"], 0)


if __name__ == "__main__":
    unittest.main()
