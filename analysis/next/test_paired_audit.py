"""Offline verification of pairing, blind request reconstruction and local raw response checks."""
from copy import deepcopy
import json
import unittest

if __package__:
    from . import paired_audit as v
else:
    import paired_audit as v


class PairedAudit(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data, cls.coords, cls.cfg = v.design("smoke", "a"*40)

    def test_sequence(self):
        self.assertEqual(self.cfg["sequence"], "48e99e30986fdcf5a2cb4a1c059d1a6c7d97c6d9009678327a5a283146ae3927")
        for phase in ("cal", "comparison", "evaluation"):
            _, coords, cfg = v.design(phase, "a"*40)
            self.assertEqual(len(coords), v.SIZES[phase])
            self.assertEqual({(arm, j) for t,b,s,j,arm in coords.values()}, set(map(tuple,cfg["conditions"])))
            self.assertFalse(any(arm=="plain" and j==1 for t,b,s,j,arm in coords.values()))

    def test_plain_and_sketch_share_exact_blind_request(self):
        for key, row in self.coords.items():
            if row[-1] != "plain":
                continue
            sketch = self.coords[key.replace("__plain__", "__sketch__")]
            x, y = v.inputs(self.data, row), v.inputs(self.data, sketch)
            self.assertEqual(v.a.request(*x,"agent",None), v.a.request(self.data,row[:4],"agent",None))
            self.assertNotEqual(v.a.request(*x,"agent",None), v.a.request(*y,"agent",None))
            self.assertEqual(v.a.request(*x,"judge","???"), v.a.request(*y,"judge","???"))
            with self.assertRaisesRegex(v.a.AuditError, "arm mismatch"):
                v.row_check(dict(arm="plain"), self.data, sketch, "smoke", set(), {})

    def test_decoded_body_and_extraction(self):
        payload = dict(choices=[dict(message=dict(content="Y\n"), finish_reason="stop")],
                       usage=dict(prompt_tokens=200), model="m", id="example")
        wire = json.dumps(payload)
        ref = dict(wire=wire,status=200,responseId="example",usage=dict(prompt_tokens=200),
                   output=dict(text="Y\n",finish="stop",model="m",responseHash=v.a.digest(wire)))
        v.verify_wire(ref)
        for key, wrong in [("wire",wire+" "), ("status",403), ("responseId","other"),
                           ("usage",{}), ("output",dict(ref["output"],text="N"))]:
            event = deepcopy(ref)
            event[key] = wrong
            with self.subTest(key=key), self.assertRaises(v.a.AuditError):
                v.verify_wire(event)

    def test_no_hypothetical_response_for_interrupted_sends(self):
        from unittest.mock import patch
        row = dict(kind="error",issue="transport",interrupted=True,intervalOnly=True,status=0,responseHash="")
        with patch.object(v.a,"records",return_value=[(1,row)]):
            self.assertEqual(v.wire_audit(None, {"responses":0})["interrupted_unresolved_sends"], 1)
            row["responseHash"]="a"*64
            with self.assertRaisesRegex(v.a.AuditError, "unresolved"):
                v.wire_audit(None, {"responses":0})


if __name__ == "__main__":
    unittest.main()
