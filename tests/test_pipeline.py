import csv
import datetime as dt
import tempfile
import unittest
from pathlib import Path
import run


class PipelineContracts(unittest.TestCase):
    def test_dates_follow_case_convention(self):
        expected=dt.date(2026,4,10)
        self.assertEqual(run.date('10/04/2026'),expected)
        self.assertEqual(run.date('2026年4月10日'),expected)
        self.assertIsNone(run.date('31/02/2026'))

    def test_zero_observed_conversions_do_not_imply_zero_uncertainty(self):
        low,high=run.wilson(0,100)
        self.assertAlmostEqual(low,0)
        self.assertGreater(high,.03)

    def test_customer_cluster_variance_preserves_repeated_customer_dependence(self):
        mean,variance=run.cluster_mean_variance([{'sub_id':'a','value':10},{'sub_id':'a','value':10},{'sub_id':'b','value':-10},{'sub_id':'b','value':-10}],'value')
        self.assertEqual(mean,0)
        self.assertEqual(variance,100)

    def test_conflicts_are_quarantined_and_new_note_exports_supersede_by_id(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);data=root/'data';data.mkdir()
            for name,(key,required) in run.FIELDS.items():
                cols=sorted(required)
                rows=[{**dict.fromkeys(cols,''),key:'a'}]
                if name=='subscribers':
                    rows.append({**rows[0],'plan_type':'different'})
                if name=='support_tickets':rows[0]['free_text_note']='old note'
                with (data/(name+'.csv')).open('w',newline='') as f:
                    w=csv.DictWriter(f,fieldnames=cols);w.writeheader();w.writerows(rows)
            new=root/'new.csv';cols=sorted(run.FIELDS['support_tickets'][1])
            with new.open('w',newline='') as f:
                w=csv.DictWriter(f,fieldnames=cols);w.writeheader();w.writerow({**dict.fromkeys(cols,''),'ticket_id':'a','free_text_note':'revised note'})
            tables,inventory,log=run.load_tables(data,root/'out',new)
            self.assertEqual(tables['subscribers'],[])
            self.assertEqual(tables['support_tickets'][0]['free_text_note'],'revised note')
            self.assertTrue(any(r['step']=='new export supersedes matching note IDs' for r in log))


if __name__=='__main__':unittest.main()
