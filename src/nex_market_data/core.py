"""Strict offline binary market depth reconstruction."""
from collections import Counter
from dataclasses import dataclass, field
from decimal import Decimal
import hashlib
from itertools import islice
import json
import re
from uuid import UUID

MS = 1_000_000
FRESH_MS = 500
PAIR_SKEW_MS = 250
MAX_FRAME = 1 << 20
MAX_LEVELS = 2048
TOKEN = re.compile(r"[0-9]{1,78}\Z")
CONDITION = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,95}\Z")
NUM = re.compile(r"[0-9]{1,12}(?:\.[0-9]{1,12})?\Z")


class ProtocolError(ValueError):
    """No affected scope could be established; fail closed."""


class Fence(ValueError):
    """A proven local condition must be resubscribed before book views are emitted."""
    def __init__(self,reason,tick=None):
        super().__init__(reason)
        self.tick=tick


def need(v, msg):
    if not v:
        raise ProtocolError(msg)


def pairs(items):
    result={}
    for key,value in items:
        need(key not in result, "duplicate JSON key")
        result[key]=value
    return result


def decode(raw):
    need(type(raw) is bytes and 0<len(raw)<=MAX_FRAME,"bounded UTF-8 frame required")
    def invalid(_):
        raise ProtocolError("nonfinite JSON")
    try:
        return json.loads(raw.decode("utf-8"), object_pairs_hook=pairs, parse_float=Decimal, parse_constant=invalid)
    except ProtocolError:
        raise
    except (ValueError,RecursionError) as ex:
        raise ProtocolError("invalid wire JSON") from ex


def num(value, *, positive=False):
    need(type(value) in (str,int,Decimal) and bool(NUM.fullmatch(str(value))),"invalid decimal")
    out=Decimal(value)
    need(not positive or out>0,"positive decimal required")
    return out


def tick(value):
    out=num(value,positive=True)
    need(out in {Decimal('0.1'),Decimal('0.01'),Decimal('0.001'),Decimal('0.0001')},"unrecognized tick")
    return out


def cursor(d,*,is_book=False):
    # Cached snapshots can omit both sequence fields. Partial keys never admit.
    if "epoch" not in d and "seq" not in d:
        return None
    ep,seq=d.get("epoch"),d.get("seq")
    try:
        need(type(ep) is str and len(ep)==36 and str(UUID(ep))==ep.lower(),"invalid publisher epoch")
    except (ValueError,TypeError) as exc:
        raise ProtocolError("invalid publisher epoch") from exc
    need(type(seq) is int and (0 if is_book else 1)<=seq<2**63,"invalid sequence number")
    return ep.lower(),seq


@dataclass(frozen=True)
class Market:
    """Caller-supplied identity for an already-known binary market."""
    condition: str
    yes: str
    no: str
    tick_size: Decimal
    observed_ns: int

    @property
    def tokens(self):
        return (self.yes, self.no)

    def valid(self):
        return (type(self.condition) is str and bool(CONDITION.fullmatch(self.condition))
                and all(type(t) is str and TOKEN.fullmatch(t) for t in self.tokens)
                and self.yes != self.no and type(self.tick_size) is Decimal
                and self.tick_size == tick(self.tick_size)
                and type(self.observed_ns) is int and self.observed_ns > 0)


@dataclass
class Book:
    bids:dict=field(default_factory=dict)
    asks:dict=field(default_factory=dict)
    cur:tuple|None=None
    exchange_ms:int=0
    receive_ns:int=0
    last_delta:tuple|None=None
    snapshot_ms:int=0

    def clone(self):
        return Book(self.bids.copy(),self.asks.copy(),self.cur,self.exchange_ms,self.receive_ns,self.last_delta,self.snapshot_ms)


@dataclass
class Pair:
    meta:Market
    books:dict=field(default_factory=dict)
    blocked:bool=False
    expected_tick:Decimal|None=None
    paired_refresh_after:int=0

@dataclass(frozen=True)
class VerifiedPair:
    condition:str
    epoch:str
    seq:int
    tokens:tuple
    # Freshness values are each leg's real observations, never frame-wide fabricated freshness.
    receive_ns:tuple
    exchange_ms:tuple
    depths:tuple

@dataclass(frozen=True)
class Decision:
    raw_sha256:str
    confirmed:tuple
    fences:tuple


def timestamp(d,wall_ns):
    t=d.get("timestamp")
    need((type(t) is int or (type(t) is str and len(t)<=16 and t.isascii() and t.isdigit()))
         and 0<int(t)<10**16,"unproven venue clock")
    t=int(t)
    if not 0<=wall_ns//MS-t<=FRESH_MS:
        raise Fence("stale_or_future_venue_timestamp")
    return t


def check_price(p, spec):
    p=num(p)
    n,d=p.as_integer_ratio()
    tn,td=spec.tick_size.as_integer_ratio()
    need(0<=p<=1 and (n*td)%(d*tn)==0,"price is outside tick grid")
    return p


def level_size(q):
    q=num(q)
    need(q.as_tuple().exponent>=-6,"quantity exceeds six decimal places")
    return q


def levels(rows,spec):
    need(type(rows) is list and len(rows)<=MAX_LEVELS,"invalid depth length")
    depth={}
    for row in rows:
        need(type(row) is dict,"invalid level")
        p=check_price(row.get("price"),spec)
        q=level_size(row.get("size"))
        need(q>0 and p not in depth,"empty/duplicate snapshot level")
        depth[p]=q
    return depth


def crossed(b):
    return b.bids and b.asks and max(b.bids)>=min(b.asks)


def immutable_depth(book):
    return (tuple(sorted(book.bids.items(), reverse=True)), tuple(sorted(book.asks.items())))


class BookReconstructor:
    """Stateful, single-threaded parser; provide local and captured clocks explicitly."""
    def __init__(self, markets, *, hash_verifier=None):
        markets=tuple(islice(markets, 65))
        need(0<len(markets)<=64 and all(type(m) is Market and m.valid() for m in markets),"invalid binary market bindings")
        need(hash_verifier is None or callable(hash_verifier), "invalid hash verifier")
        need(len({m.condition for m in markets})==len(markets),"duplicate condition binding")
        need(len({t for m in markets for t in m.tokens})==2*len(markets),"duplicate outcome binding")
        self.pairs={m.condition:Pair(m) for m in markets}
        self.stats=Counter()
        self.hash_verifier=hash_verifier
        self.last_mono=0
        self.last_wall=0

    def reset_transport(self, conditions=None):
        """Invalidate books after a known transport break. A condition fence survives."""
        conditions=tuple(self.pairs if conditions is None else islice(conditions, 65))
        need(len(conditions)<=64 and all(type(c) is str and c in self.pairs for c in conditions),
             "unknown market condition")
        for c in conditions:
            self.pairs[c].books.clear()
            self.pairs[c].paired_refresh_after=0
            # A socket reconnect does not itself clear a pending tick fence.
            # Explicit resynchronization remains necessary for previously fenced conditions.

    def resynchronize(self,c,meta=None):
        """Acknowledge an externally established fresh stream; wait for its two books."""
        need(type(c) is str and c in self.pairs, "unknown market condition")
        pair=self.pairs[c]
        if pair.expected_tick is not None:
            need(type(meta) is Market and meta.valid() and meta.condition==c
                 and meta.tokens==pair.meta.tokens
                 and meta.tick_size==pair.expected_tick and meta.observed_ns>pair.meta.observed_ns,
                 "tick recovery needs fresh concordant metadata for both outcomes")
            pair.meta=meta
        elif meta is not None:
            need(meta==pair.meta,"unexpected metadata switch during resync")
        pair.books.clear()
        pair.paired_refresh_after=0
        pair.blocked=False
        pair.expected_tick=None

    def _book(self,msg,prev,market,t,receive_ns):
        announced=msg.get("tick_size")
        if announced is not None and tick(announced)!=market.tick_size:
            raise Fence("tick_change",tick(announced))
        cur=cursor(msg,is_book=True)
        if prev is not None and prev.cur is not None:
            if cur is None or cur[0]!=prev.cur[0]:
                raise Fence("publisher_epoch_restart_or_cache_regression")
            if cur[1]<prev.cur[1]:
                self.stats["old_snapshot"]+=1
                return prev
        if prev is not None and t<prev.exchange_ms:
            raise Fence("exchange_clock_regression")
        b=Book(levels(msg.get("bids"),market),levels(msg.get("asks"),market),cur,t,receive_ns,snapshot_ms=t)
        if prev is not None and cur is not None and cur==prev.cur:
            equal=(b.bids,b.asks)==(prev.bids,prev.asks)
            if t==prev.exchange_ms:
                if not equal:
                    raise Fence("conflicting_snapshot_at_same_sequence_and_time")
                self.stats["duplicate_snapshot"]+=1
                return prev
            # A newer authoritative full snapshot can replace depth at the
            # same cursor. Require both legs to refresh before publication.
            b.last_delta=None
            self.stats["same_cursor_full_refresh"]+=1
        return b

    def _delta(self,msg,prev,market,t,receive_ns):
        need(msg.get("side") in ("BUY","SELL"),"invalid level side")
        p=check_price(msg.get("price"),market)
        q=level_size(msg.get("size"))
        cur=cursor(msg)
        if prev is None:
            self.stats["delta_before_snapshot"]+=1
            return None
        if prev.cur is not None:
            if cur is None or cur[0]!=prev.cur[0]:
                raise Fence("publisher_epoch_restart_or_unsequenced_delta")
            if cur[1]<=prev.cur[1]:
                if cur==prev.cur and prev.last_delta is not None and (msg["side"],p,q)!=prev.last_delta:
                    raise Fence("conflicting_duplicate")
                self.stats["duplicate" if cur==prev.cur else "out_of_order_duplicate"]+=1
                return prev
            if cur[1]!=prev.cur[1]+1:
                raise Fence("sequence_gap")
        if t<prev.exchange_ms:
            raise Fence("exchange_clock_regression")
        nxt=prev
        book=nxt.bids if msg["side"]=="BUY" else nxt.asks
        if q:
            book[p]=q
        else:
            book.pop(p,None)
        need(len(book)<=MAX_LEVELS,"depth resource cap")
        nxt.cur,nxt.exchange_ms,nxt.receive_ns,nxt.last_delta=cur,t,receive_ns,(msg["side"],p,q)
        return nxt

    def _view(self,p,wall_ns,mono_ns):
        b1,b2=(p.books.get(t) for t in p.meta.tokens)
        if (b1 is None or b2 is None or b1.cur is None or b1.cur!=b2.cur
                or min(b1.snapshot_ms,b2.snapshot_ms)<p.paired_refresh_after):
            return None
        if not (all(0<=mono_ns-b.receive_ns<=FRESH_MS*MS and 0<=wall_ns//MS-b.exchange_ms<=FRESH_MS
                    for b in (b1,b2)) and abs(b1.exchange_ms-b2.exchange_ms)<=PAIR_SKEW_MS
                and abs(b1.receive_ns-b2.receive_ns)<=PAIR_SKEW_MS*MS
                and b1.bids and b1.asks and b2.bids and b2.asks):
            return None
        return VerifiedPair(p.meta.condition,*b1.cur,p.meta.tokens,
                            (b1.receive_ns,b2.receive_ns),(b1.exchange_ms,b2.exchange_ms),
                            tuple(immutable_depth(b) for b in (b1,b2)))

    def apply(self,raw,*,wall_ns,mono_ns):
        need(type(wall_ns) is int and type(mono_ns) is int and wall_ns>0 and wall_ns>=self.last_wall and mono_ns>=self.last_mono,
             "local ingress clock regressed")
        d=decode(raw)
        events=d if type(d) is list else [d]
        need(0<len(events)<=512 and all(type(e) is dict for e in events),"invalid frame batch")
        grouped={}
        for e in events:
            kind,c=e.get("event_type"),e.get("market")
            if kind=="new_market":
                continue  # discovery information never creates a trusted binding
            if kind=="market_resolved":
                c=c or e.get("condition_id")
            need(type(c) is str and c in self.pairs,"event not bound to known market")
            grouped.setdefault(c,[]).append(e)
        self.last_mono=mono_ns
        self.last_wall=wall_ns
        confirmed,fences=[],[]
        for c,group in grouped.items():
            pair=self.pairs[c]
            if pair.blocked:
                self.stats["blocked_frames"]+=1
                continue
            staged=pair.books.copy()
            touched=set()
            updates={}
            hints={}
            barrier=pair.paired_refresh_after
            try:
                for e in group:
                    kind=e.get("event_type")
                    need(type(kind) is str, "unsupported market event type")
                    if kind=="market_resolved":
                        raise Fence("market_resolved")
                    if kind in {"best_bid_ask","last_trade_price"}:
                        need(e.get("asset_id") in pair.meta.tokens,"ambiguous observation ownership")
                        self.stats["observation_only"]+=1
                        continue
                    if kind=="tick_size_change":
                        need(e.get("asset_id") in pair.meta.tokens,"ambiguous tick scope")
                        old=pair.meta.tick_size
                        need(tick(e.get("old_tick_size"))==old,"tick history mismatch")
                        new=tick(e.get("new_tick_size"))
                        if new!=old:
                            raise Fence("tick_change",new)
                        continue
                    need(kind in {"book","price_change"},"unsupported market event type")
                    et=timestamp(e,wall_ns)
                    rows=e.get("price_changes") if kind=="price_change" else [e]
                    need(type(rows) is list and 0<len(rows)<=512,"invalid price level batch")
                    for msg in rows:
                        need(type(msg) is dict and msg.get("asset_id") in pair.meta.tokens,"wrong condition/token")
                        token=msg["asset_id"]
                        hv=msg.get("hash")
                        need(hv is None or (type(hv) is str and len(hv)<=256),"invalid optional hash")
                        old=staged.get(token)
                        if kind=="book":
                            nxt=self._book(msg,old,pair.meta,et,mono_ns)
                            if nxt is not old:
                                if (old is not None and nxt.cur is not None and nxt.cur==old.cur
                                        and (nxt.bids,nxt.asks)!=(old.bids,old.asks)):
                                    # A further refresh on the same side may arrive before
                                    # the peer caught up to the previous depth change.
                                    barrier=max(barrier,nxt.snapshot_ms)
                                staged[token]=nxt
                                touched.add(token)
                                updates[token]=hv
                                hints.pop(token,None)
                        else:
                            prior=(old.cur,old.exchange_ms,old.receive_ns) if old is not None else None
                            candidate=old
                            if old is not None and token not in touched:
                                # Clone only updates with a chance of applying.
                                # Duplicates may be compared without changing the prior map.
                                next_cur=cursor(msg)
                                if old.cur is None or (next_cur is not None and next_cur[1]>old.cur[1]):
                                    candidate=old.clone()
                            nxt=self._delta(msg,candidate,pair.meta,et,mono_ns)
                            if nxt is not None and (nxt is not old or (nxt.cur,nxt.exchange_ms,nxt.receive_ns)!=prior):
                                staged[token]=nxt
                                touched.add(token)
                                updates[token]=hv
                                hints[token] = msg
                for token in touched:
                    b=staged[token]
                    if crossed(b):
                        raise Fence("locked_or_crossed_book")
                    msg=hints.get(token,{})
                    for key,actual in (("best_bid",max(b.bids,default=Decimal(0))),
                                       ("best_ask",min(b.asks,default=Decimal(1)))):
                        if msg.get(key) not in (None,"") and num(msg[key])!=actual:
                            raise Fence("advertised_best_price_differs_from_depth")
                    hv=updates.get(token)
                    if hv:
                        if self.hash_verifier is None:
                            self.stats["unverified_hashes"]+=1
                        else:
                            try:
                                verdict=self.hash_verifier(token, immutable_depth(b), hv)
                            except Exception as ex:
                                raise Fence("hash_verifier_error") from ex
                            if verdict is not True:
                                raise Fence("venue_hash_mismatch")
                    else:
                        self.stats["missing_hashes"]+=1
                pair.books=staged
                pair.paired_refresh_after=barrier
                view=self._view(pair,wall_ns,mono_ns) if touched else None
                if view is not None:
                    confirmed.append(view)
                    self.stats["verified_pairs"]+=1
            except (Fence,ProtocolError) as ex:
                pair.books.clear()
                pair.paired_refresh_after=0
                pair.blocked=True
                pair.expected_tick=ex.tick if isinstance(ex,Fence) else None
                self.stats["scoped_fences"]+=1
                fences.append((c,str(ex)))
        return Decision(hashlib.sha256(raw).hexdigest(),tuple(confirmed),tuple(fences))
