import json
from decimal import Decimal as D, localcontext
import unittest

from nex_market_data import BookReconstructor, Market, ProtocolError

W = 1_800_000_000_000_000_000
MS = 1_000_000
E = "126cc145-d878-4859-be7a-9c02e0ad5d4b"
F = "c8331832-9dd7-4bfc-a450-d9163cf283f3"
A = Market("sample-a", "101", "102", D("0.01"), W)
B = Market("sample-b", "103", "104", D("0.01"), W)


def book(a, token, s, t=0, ep=E, p="0.40", **extra):
    fields = {"market": a.condition, "event_type": "book", "asset_id": token,
              "timestamp": W//MS+t, "bids": [{"price": p, "size": "12"}],
              "asks": [{"price": "0.61", "size": "10"}]} | extra
    if s is not None:
        fields.update(epoch=ep, seq=s)
    return fields


def delta(a, s, t=0, ep=E, qty="11", tokens=None, price="0.40", **extra):
    return {"market": a.condition, "event_type": "price_change", "timestamp": W//MS+t,
            "price_changes": [
                {"asset_id": token, "epoch": ep, "seq": s, "price": price, "size": qty, "side": "BUY"}
                | extra for token in (a.tokens if tokens is None else tokens)]}


class CoreTests(unittest.TestCase):
    def setUp(self):
        self.b = BookReconstructor((A, B))

    def apply(self, events, t=0):
        raw = json.dumps(events).encode()
        return self.b.apply(raw, wall_ns=W+t*MS, mono_ns=t*MS)

    def paired(self, a=A, s=1, t=0, ep=E, p="0.40"):
        return [book(a, tok, s, t, ep, p) for tok in a.tokens]

    def test_partial_pair_and_absolute_size(self):
        self.assertFalse(self.apply(book(A, A.yes, 1)).confirmed)
        self.assertFalse(self.apply(delta(A, 2, 1, tokens=(A.yes,)), 1).confirmed)
        self.assertFalse(self.apply(book(A, A.no, 1, 2), 2).confirmed)
        result = self.apply(delta(A, 2, 3, tokens=(A.no,)), 3).confirmed[0]
        self.assertEqual((result.seq, result.tokens, result.receive_ns), (2, A.tokens, (MS, 3*MS)))
        self.assertTrue(all(side[0] == ((D("0.40"), D("11")),) for side in result.depths))

    def test_gap_is_local_and_no_partial_leak(self):
        self.apply(self.paired()+self.paired(B))
        d = self.apply([delta(A, 2, 1, tokens=(A.yes,)),
                        delta(A, 3, 1, tokens=(A.no,)), delta(B, 2, 1)], 1)
        self.assertEqual(d.fences, ((A.condition,"sequence_gap"),))
        self.assertEqual([x.condition for x in d.confirmed], [B.condition])
        self.assertEqual(self.b.pairs[A.condition].books, {})
        self.b.reset_transport((A.condition,))
        self.assertFalse(self.apply(self.paired(A, 3, 2), 2).confirmed)
        self.b.resynchronize(A.condition)
        self.assertEqual(self.apply(self.paired(A, 3, 3), 3).confirmed[0].seq, 3)

    def test_duplicate_out_of_order_and_conflict(self):
        self.apply(self.paired())
        self.apply(delta(A, 2, 1), 1)
        self.assertFalse(self.apply(delta(A, 2, 2), 2).confirmed)
        self.assertFalse(self.apply(delta(A, 1, 3), 3).confirmed)
        self.assertEqual((self.b.stats["duplicate"], self.b.stats["out_of_order_duplicate"]), (2,2))
        d = self.apply(delta(A,2,4,qty="99"),4)
        self.assertEqual(d.fences, ((A.condition,"conflicting_duplicate"),))

    def test_epoch_and_unsequenced_cache(self):
        self.assertFalse(self.apply(self.paired(s=None)).confirmed)
        self.assertEqual(self.apply(delta(A,2,1),1).confirmed[0].seq,2)
        d = self.apply(delta(A,3,2,ep=F),2)
        self.assertEqual(d.fences[0][1], "publisher_epoch_restart_or_unsequenced_delta")
        self.b.resynchronize(A.condition)
        self.assertEqual(self.apply(self.paired(s=1,t=3,ep=F),3).confirmed[0].epoch,F)

    def test_same_cursor_full_refresh_needs_two_books(self):
        self.apply(self.paired())
        self.assertFalse(self.apply(book(A,A.yes,1,1,p="0.41"),1).confirmed)
        self.assertEqual(self.apply(book(A,A.no,1,2),2).confirmed[0].seq,1)

    def _second_full_refresh_advances_fence(self, first, other):
        self.assertEqual(len(self.apply(self.paired()).confirmed),1)
        self.assertFalse(self.apply(book(A,first,1,1,p="0.41"),1).confirmed)
        self.assertFalse(self.apply(book(A,first,1,2,p="0.42"),2).confirmed)
        delayed = self.apply(book(A,other,1,1),3)
        self.assertFalse(delayed.confirmed)
        self.assertFalse(delayed.fences)  # a slow peer is allowed to catch up
        fresh=self.apply(book(A,other,1,2),4)
        self.assertEqual(len(fresh.confirmed),1)
        self.assertEqual(fresh.confirmed[0].exchange_ms,(W//MS+2,W//MS+2))

    def test_second_same_cursor_yes_refresh_blocks_older_no(self):
        self._second_full_refresh_advances_fence(A.yes,A.no)

    def test_second_same_cursor_no_refresh_blocks_older_yes(self):
        self._second_full_refresh_advances_fence(A.no,A.yes)

    def test_scoped_tick_change_requires_fresh_metadata(self):
        self.apply(self.paired())
        result = self.apply({"market":A.condition,"event_type":"tick_size_change","asset_id":A.yes,
                             "old_tick_size":"0.01","new_tick_size":"0.001"})
        self.assertEqual(result.fences, ((A.condition,"tick_change"),))
        with self.assertRaises(ProtocolError):
            self.b.resynchronize(A.condition, Market(A.condition,A.yes,A.no,D(".001"),W))
        self.b.resynchronize(A.condition,Market(A.condition,A.yes,A.no,D(".001"),W+MS))
        self.assertEqual(len(self.apply(self.paired(t=1,p="0.401"),1).confirmed),1)

    def test_optional_hash_and_immutable_callback_depth(self):
        seen=[]
        def verifier(token, depth, hv):
            seen.append((token,depth,hv))
            return hv=="demo"
        self.b=BookReconstructor((A,),hash_verifier=verifier)
        self.apply(self.paired())
        self.assertEqual(seen,[])
        good=self.apply(delta(A,2,1,hash="demo"),1)
        self.assertEqual(len(good.confirmed),1)
        self.assertIsInstance(seen[0][1],tuple)
        self.assertEqual(self.apply(delta(A,3,2,hash="wrong"),2).fences,
                         ((A.condition,"venue_hash_mismatch"),))

    def test_advertised_top_disagreement_and_tick_grid(self):
        self.apply(self.paired())
        self.assertEqual(self.apply(delta(A,2,1,best_bid="0.41"),1).fences,
                         ((A.condition,"advertised_best_price_differs_from_depth"),))
        self.b.resynchronize(A.condition)
        self.assertEqual(self.apply(self.paired(t=2,p="0.401"),2).fences,
                         ((A.condition,"price is outside tick grid"),))

    def test_stale_sibling_and_clock_regression(self):
        self.apply(self.paired())
        self.assertFalse(self.apply(delta(A,2,300,tokens=(A.yes,)),300).confirmed)
        self.assertFalse(self.apply(delta(A,2,560,tokens=(A.no,)),560).confirmed)
        with self.assertRaisesRegex(ProtocolError,"clock regressed"):
            self.apply(self.paired(t=559),559)

    def test_premature_deltas_do_not_create_snapshot(self):
        self.assertFalse(self.apply(delta(A,1)).confirmed)
        self.assertEqual(self.b.stats["delta_before_snapshot"],2)
        self.assertEqual(self.b.pairs[A.condition].books,{})

    def test_hash_verifier_failure_and_untrusted_unknown_market(self):
        def error(*_):
            raise RuntimeError("external verifier")
        self.b=BookReconstructor((A,), hash_verifier=error)
        self.apply(self.paired())
        self.assertEqual(self.apply(delta(A,2,1,hash="value"),1).fences,
                         ((A.condition,"hash_verifier_error"),))
        with self.assertRaisesRegex(ProtocolError,"not bound"):
            self.apply(self.paired(B,t=2),2)

    def test_malformed_input_and_duplicate_keys(self):
        for raw in (b'{"market":"first","market":"second"}',b'{"n":NaN}',b"[\xff]", b'['*2000):
            with self.subTest(raw=raw[:90]), self.assertRaises(ProtocolError):
                self.b.apply(raw,wall_ns=W,mono_ns=0)
        self.assertEqual(self.apply({"market":A.condition,"event_type":[]}).fences,
                         ((A.condition,"unsupported market event type"),))

    def test_tick_grid_is_independent_of_global_decimal_precision(self):
        with localcontext() as ctx:
            ctx.prec=1
            r = self.apply(self.paired(p="0.43"))
        self.assertEqual(len(r.confirmed),1)

    def test_unscoped_mixed_frame_commits_nothing(self):
        invalid={"market":"unknown","event_type":"book"}
        with self.assertRaisesRegex(ProtocolError,"not bound"):
            self.apply(self.paired()+[invalid])
        self.assertEqual(self.b.pairs[A.condition].books,{})

if __name__=="__main__":
    unittest.main()
