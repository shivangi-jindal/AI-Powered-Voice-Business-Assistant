import os, tempfile, unittest
import app as api

class LedgerFlowTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(); api.DB=os.path.join(self.tmp.name,'test.db'); api.init(); self.client=api.app.test_client()
        with api.conn() as c:
            self.customer=c.execute('INSERT INTO customers(name,mobile,created_at) VALUES(?,?,?)',('Ramesh','9999999999',api.now())).lastrowid
            self.supplier=c.execute('INSERT INTO suppliers(name,mobile,created_at) VALUES(?,?,?)',('Sharma Traders','8888888888',api.now())).lastrowid
    def tearDown(self): self.tmp.cleanup()
    def post_tx(self,kind,amount,party=None,mode='cash'):
        return self.client.post('/api/transactions',json={'kind':kind,'amount':amount,'party_id':party,'payment_mode':mode,'description':kind})
    def test_customer_credit_and_repayment_are_ledger_driven_not_sales(self):
        self.assertEqual(self.post_tx('credit_sale',500,self.customer).status_code,201)
        self.assertEqual(self.post_tx('repayment',200,self.customer).status_code,201)
        ledger=self.client.get(f'/api/ledger/customer/{self.customer}').get_json()
        self.assertEqual(ledger['balance'],300)
        self.assertEqual([x['entry_type'] for x in ledger['entries']],['debit','credit'])
        dash=self.client.get('/api/dashboard').get_json()
        self.assertEqual(dash['customer_outstanding'],300)
        with api.conn() as c: self.assertEqual(c.execute("SELECT COUNT(*) FROM transactions WHERE kind='sale'").fetchone()[0],0)
    def test_repayment_cannot_exceed_balance(self):
        self.assertEqual(self.post_tx('repayment',20,self.customer).status_code,400)
    def test_supplier_purchase_and_payment(self):
        self.assertEqual(self.post_tx('purchase',2500,self.supplier).status_code,201)
        self.assertEqual(self.post_tx('supplier_payment',1000,self.supplier).status_code,201)
        ledger=self.client.get(f'/api/ledger/supplier/{self.supplier}').get_json()
        self.assertEqual(ledger['balance'],1500)
        dash=self.client.get('/api/dashboard').get_json()
        self.assertEqual(dash['supplier_payable'],1500)
        self.assertEqual(dash['cash_collections'],0)
        with api.conn() as c: self.assertEqual(c.execute("SELECT COUNT(*) FROM transactions WHERE kind='purchase'").fetchone()[0],1)
    def test_cancel_keeps_history_and_reverses_ledger_entry(self):
        tid=self.post_tx('credit_sale',700,self.customer).get_json()['id']
        self.assertEqual(self.client.post(f'/api/transactions/{tid}/cancel').status_code,200)
        ledger=self.client.get(f'/api/ledger/customer/{self.customer}').get_json()
        self.assertEqual(ledger['balance'],0)
        self.assertEqual(self.client.get('/api/transactions').get_json()[0]['status'],'cancelled')
    def test_opening_balances_and_initial_supplier_partial_payment(self):
        customer=self.client.post('/api/customers',json={'name':'Meena','mobile':'7777777777','opening_balance':500}).get_json()['id']
        supplier=self.client.post('/api/suppliers',json={'name':'Rice wholesaler','opening_balance':1000}).get_json()['id']
        self.assertEqual(self.client.get(f'/api/ledger/customer/{customer}').get_json()['balance'],500)
        self.assertEqual(self.client.get(f'/api/ledger/supplier/{supplier}').get_json()['balance'],1000)
        r=self.client.post('/api/transactions',json={'kind':'purchase','amount':2500,'amount_paid':1000,'party_id':supplier,'payment_mode':'upi','items':[{'product':'Rice','quantity':50,'unit':'kg'}]})
        self.assertEqual(r.status_code,201)
        self.assertEqual(self.client.get(f'/api/ledger/supplier/{supplier}').get_json()['balance'],2500)
        purchase=next(x for x in self.client.get('/api/transactions').get_json() if x['kind']=='purchase')
        self.assertEqual(purchase['payment_status'],'partial')
    def test_voice_parser_is_deterministic_and_does_not_commit(self):
        result=self.client.post('/api/assistant/interpret',json={'text':'Ramesh ko 500 rupaye ka udhaar diya'}).get_json()
        self.assertEqual(result['intent'],'record_credit_sale')
        self.assertEqual(result['entities']['amount'],500)
        self.assertEqual(result['entities']['party_name'],'ramesh')
        self.assertFalse(result['ai_configured'])
        with api.conn() as c: self.assertEqual(c.execute('SELECT COUNT(*) FROM transactions').fetchone()[0],0)

if __name__=='__main__': unittest.main()
