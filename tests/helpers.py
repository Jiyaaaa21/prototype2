"""Shared builders for synthetic test data."""
import numpy as np
import pandas as pd

from src.analysis import drivers as dr


class World:
    """Builds the four raw tables from simple order specs."""
    def __init__(self):
        self.orders, self.items, self.reviews, self.customers = [], [], [], []
        self._n = 0

    def order(self, month_or_ts, *, cust, status="delivered", price=100.0, freight=10.0, n_items=1,
              est="+10d", delivered="+5d", score=None, seller="s1"):
        self._n += 1
        oid = f"o{self._n}"
        ts = pd.Timestamp(month_or_ts if len(month_or_ts) > 7 else month_or_ts + "-10")
        shift = lambda x: None if x is None else (ts + pd.Timedelta(x.replace("d", "")) if isinstance(x, str) and x[0] in "+-" else pd.Timestamp(x))
        self.orders.append({"order_id": oid, "customer_id": f"cid{self._n}", "order_status": status,
                            "order_purchase_timestamp": ts, "order_delivered_customer_date": shift(delivered),
                            "order_estimated_delivery_date": shift(est)})
        self.customers.append({"customer_id": f"cid{self._n}", "customer_unique_id": cust})
        for _ in range(n_items if price is not None else 0):
            self.items.append({"order_id": oid, "seller_id": seller, "price": price / n_items,
                               "freight_value": freight / n_items})
        for s in ([] if score is None else np.atleast_1d(score)):
            self.reviews.append({"order_id": oid, "review_score": float(s)})
        return oid

    def frame(self):
        reviews = pd.DataFrame(self.reviews, columns=["order_id", "review_score"])
        return dr.build_order_frame(pd.DataFrame(self.orders), pd.DataFrame(self.items), reviews,
                                    pd.DataFrame(self.customers))

    def items_df(self):
        return pd.DataFrame(self.items)


MONTHS8 = [f"2017-0{m}" for m in range(1, 9)]
