"""No live scores. Exercise both study arms from made-up observations through independent validation."""
from dataclasses import replace
from pathlib import Path
import tempfile
import unittest

if __package__:
    from . import paired_audit as audit, paired_data as data, paired_study as study
    from . import paired_evaluate as val, panel, score_check
    from .test_replay import synthetic
    from .test_partial import missing
else:
    import paired_audit as audit
    import paired_data as data
    import paired_study as study
    import paired_evaluate as val
    import panel
    import score_check
    from test_replay import synthetic
    from test_partial import missing


def arms(split,n=2):
    result = {a:synthetic(split,n,seed=4981+i) for i,a in enumerate(data.ARMS)}
    ds = result["plain"]
    for key,block in ds.blocks.items():
        ds.blocks[key] = tuple(tuple(tuple(replace(c,bits=c.bits[:2],tokens=c.tokens[:1]) for c in col)
                                         for col in stage) for stage in block)
    return result


def vertices(ds):
    rows = (dict(base=c.context[0], config_id=c.context[-1], task_id=c.tid, trial=0,
                 success=bool(c.bits[1]) if c.bits[1] is not None else "infra_error") for c in ds.cells())
    return score_check.rate_vertices(rows,12*len(ds.blocks)//2)


class Study(unittest.TestCase):
    def setUp(self):
        parent = panel.ROOT/"analysis/out"
        parent.mkdir(parents=True,exist_ok=True)
        tmp = tempfile.TemporaryDirectory(dir=parent)
        self.addCleanup(tmp.cleanup)
        self.out = Path(tmp.name)

    def test_manifest_assembly_no_invented_replicates(self):
        raw,coords,_ = audit.design("smoke","a"*40)
        rows = {key:dict(arm=arm,trial=j,proxy=True,success=False,prompt_tokens=15,completion_tokens=5,
                         judge_tokens=4,failure_reason="syntax",final_answer="bad")
                for key,(t,b,s,j,arm) in coords.items()}
        key = next(k for k,v in rows.items() if v["arm"]=="plain")
        rows[key]["proxy"]=None
        ds = data.assemble("smoke",raw,rows,{})
        self.assertEqual(len(ds["plain"].missing),1)
        self.assertEqual(ds["plain"].missing[0]["uid"],key)
        self.assertEqual(len(ds["sketch"].missing),0)
        self.assertTrue(all(c.bits==(1,0,1,0) and c.same_text for c in ds["sketch"].cells()))
        self.assertTrue(all(len(c.bits)==2 and c.tokens==(24,) for c in ds["plain"].cells()))
        self.assertEqual(len(data.paired_changes(ds)),16)
        self.assertEqual(sum(x["a_missing"] for x in data.breakdown("plain",ds["plain"])
                         if x["family"]==x["style"]==x["harder"]=="*"),1)
        rows[key]["arm"]="sketch"
        with self.assertRaisesRegex(ValueError,"Coordinate mismatch"):
            data.assemble("smoke",raw,rows,{})

    def test_no_discordance_and_holm_four(self):
        cases = {}
        result = {}
        for a in data.ARMS:
            result[a] = dict(blocks=8, primary={})
            cases[a] = []
            for b in panel.BASES:
                x = int((a,b)==("sketch","glm"))
                result[a]["primary"][b] = dict(directly_observed=dict(n=8,introduced=x*8,repaired=0))
                cases[a].extend(dict(block=i,base=b,net=x) for i in range(8))
            gap = [50,50] if a=="sketch" else [0,0]
            result[a]["primary"]["all"]=dict(preregistered_net_pp=gap,reachable_net_pp=gap)
        stats = study.paired_inference(result,cases,draws=40)
        self.assertEqual(stats["tests"]["plain_qwen"]["p_exact"],1)
        self.assertEqual(stats["tests"]["sketch_glm"]["p_holm_four"],4*2/2**8)
        self.assertEqual(stats["paired_descriptive"]["sketch_minus_plain"]["percentile95_pp"],[50,50])

    def run_pipeline(self,comp,cal,valid):
        result = study.select(cal,comp,self.out,draws=73)
        choices = val.read_lock(self.out)
        scores = val.validate(self.out,choices,valid,reps=59)
        self.assertEqual(len(choices["plain"][2]),4)
        for arm in data.ARMS:
            n = len(choices[arm][2])
            check = score_check.verify_files(self.out/arm,vertices(valid[arm]),2,n,3 if n==4 else 23)
            self.assertEqual(check["scores"],3*n)
        return result,scores

    def test_complete_and_lock_mismatch(self):
        comp,cal = arms("comparison"),synthetic("cal")
        info,scores = self.run_pipeline(comp,cal,arms("evaluation"))
        self.assertTrue(info["tests_enabled"])
        self.assertEqual(len(info["tests"]),4)
        self.assertEqual(len(scores["plain"]["complete_block_descriptive"]),3)
        stats = scores["sketch"]["complete_block_descriptive"]
        self.assertEqual(stats["adaptive__rerun_only"]["level"],.975)
        self.assertEqual(stats["single__raw"]["level"],.95)
        with self.assertRaisesRegex(ValueError,"separate"):
            study.select(cal,comp,self.out)
        path = self.out/"sketch/joint-choices.jsonl"
        path.write_bytes(path.read_bytes()+b"\n")
        with self.assertRaisesRegex(ValueError,"changed"):
            val.read_lock(self.out)

    def test_trial1_missing_retains_first_run_tests(self):
        comp = arms("comparison")
        missing(comp["sketch"],"glm",0,0,0,1,2)
        info,scores = self.run_pipeline(comp,synthetic("cal"),arms("evaluation"))
        self.assertTrue(info["tests_enabled"])
        stats = scores["sketch"]["complete_block_descriptive"]
        self.assertEqual(stats["single__full"]["blocks"],2)
        self.assertEqual(stats["adaptive__review_only"]["blocks"],1)

    def test_one_missing_first_run_disables_all_tests(self):
        comp = arms("comparison")
        missing(comp["plain"],"glm",0,0,0,1,0)
        valid = arms("evaluation")
        missing(valid["sketch"],"qwen",1,1,1,2,1)
        info,scores = self.run_pipeline(comp,synthetic("cal"),valid)
        self.assertFalse(info["tests_enabled"])
        self.assertEqual(info["tests"],{})
        self.assertEqual(info["complete_four_way_blocks"],[1])
        self.assertEqual(scores["sketch"]["complete_block_descriptive"],{})
        self.assertEqual(len(scores["sketch"]["full_panel_ranges"]),23)

    def test_calibration_missing_leaves_primary_intact(self):
        cal=synthetic("cal")
        missing(cal,"glm",0,0,0,1,2)
        info,scores = self.run_pipeline(arms("comparison"),cal,arms("evaluation"))
        self.assertTrue(info["tests_enabled"])
        self.assertFalse(scores["sketch"]["dynamic"])
        self.assertEqual(len(scores["sketch"]["full_panel_ranges"]),3)

    def test_enumeration_limit_preserves_primary(self):
        comp = arms("comparison")
        for t in range(15):
            missing(comp["sketch"],"glm",0,0,t//6,t%6,2)
        info,scores = self.run_pipeline(comp,synthetic("cal"),arms("evaluation"))
        self.assertTrue(info["tests_enabled"])
        stats = scores["sketch"]["complete_block_descriptive"]
        self.assertEqual(stats["single__full"]["blocks"],2)
        self.assertEqual(stats["adaptive__review_only"]["blocks"],1)
        self.assertEqual(scores["sketch"]["not_enumerated"][0]["required_bits"],15)
        self.assertEqual(len(scores["sketch"]["not_enumerated"][0]["retained"]),17)

    def test_no_second_run_dependencies_in_retained_policies(self):
        tables,fixed=panel.calibration(synthetic("cal"))
        ds=arms("comparison",1)["sketch"]
        all_choices=list(study.partial.decision_scenarios(ds,tables,fixed))
        for key,block in ds.blocks.items():
            ds.blocks[key]=tuple(tuple(tuple(replace(c,bits=c.bits[:2],tokens=c.tokens[:1]) for c in col)
                                       for col in stage) for stage in block)
        first_choices=list(study.basic_scenarios(ds,tables,fixed))
        for full,initial in zip(all_choices,first_choices,strict=True):
            self.assertEqual((full["block"],full["base"]),(initial["block"],initial["base"]))
            for name,record in initial["methods"].items():
                original=full["methods"][name]
                self.assertEqual(record["transcript"],original["transcript"])
                self.assertEqual(record["weights"],original["weights"])
                self.assertEqual(record["metrics"],{k:v for k,v in original["metrics"].items()
                                                   if k!="final_both_h"})

    def test_unenumerated_first_has_explicit_outer_bounds(self):
        comp = arms("comparison")
        for t in range(15):
            missing(comp["plain"],"qwen",1,1,t//6,t%6,0)
        info,scores = self.run_pipeline(comp,synthetic("cal"),arms("evaluation"))
        self.assertFalse(info["tests_enabled"])
        stats = info["primary"]["plain"]["qwen"]
        self.assertEqual(stats["not_enumerated"],1)
        self.assertIsNone(stats["reachable"])
        self.assertEqual(stats["outer_net_pp"],stats["preregistered_net_pp"])
        self.assertEqual(scores["plain"]["complete_block_descriptive"]["single__full"]["blocks"],1)


if __name__=="__main__":
    unittest.main()
