from fractions import Fraction as F
import unittest

if __package__:
    from . import score_check as sc
else:
    import score_check as sc


class ScoreTest(unittest.TestCase):
    def test_shared_validation_endpoint(self):
        a, b = (1,0,0,0), (0,1,0,0)
        rows = {}
        vertices = {}
        for base in sc.c.MODELS:
            rows[base,0] = [dict(l=a,r=b)]
            rows[base,1] = [dict(l=b,r=a)]
            vertices[base] = [(F(0),F(1,2),F(0),F(0)),(F(1),F(1,2),F(0),F(0))]
        bounds = sc.bounds(rows,vertices,{"l","r"},[("l","r")])
        # A missing validation label is shared across two opposite choices.
        self.assertEqual(bounds["all","l","r"], (4,0,0,4,4))
        self.assertEqual(bounds["all","l",None], (4,25,75,0,0))

    def test_shared_selection_assignment(self):
        rows = {(base,0):[dict(l=(1,0,0,0),r=(1,0,0,0)),dict(l=(0,1,0,0),r=(0,1,0,0))]
                for base in sc.c.MODELS}
        vertices = {base:[(F(0),F(1,3),F(0),F(0))] for base in sc.c.MODELS}
        bounds = sc.bounds(rows,vertices,{"l","r"},[("l","r")])
        self.assertEqual(bounds["all","l","r"],(2,0,0,0,0))
        self.assertEqual(bounds["glm","l",None],(1,0,F(100,3),0,0))

    def test_exact_uniform_reference(self):
        row = dict(weights=[F("0.3333333333333333"),F("0.6666666666666666"),0,0],
                   transcript=[dict(path=[[0,1],[0]],probability="1/3"),
                               dict(path=[[0,1],[1]],probability="2/3")])
        self.assertEqual(sc.distribution("uniform_one",row), (F(1,3),F(2,3),0,0))
        row["transcript"][0]["probability"]="1/4"
        with self.assertRaises(sc.c.Mismatch):
            sc.distribution("uniform_one",row)

    def test_rates_retain_denominators(self):
        entries = [dict(base=b, config_id=s, trial=0, task_id=t, success=True if t else "infra_error")
                   for t in range(2) for b in sc.c.MODELS for s in sc.c.STYLES]
        points = sc.rate_vertices(entries, 2)
        self.assertEqual(len(points["glm"]),16)
        self.assertEqual(points["qwen"][0],(F(1,2),)*4)
        self.assertEqual(points["qwen"][-1],(1,)*4)
        with self.assertRaises(sc.c.Mismatch):
            sc.rate_vertices(entries+entries[:1],2)


if __name__ == "__main__":
    unittest.main()
