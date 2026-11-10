"""
Stage 3 - hotels: the departure ensemble's trees walked all at once in numpy. A speed-up only: same numbers.

roll_forward() predicts one day at a time (day t's house is day t-1's prediction), so each day the ensemble runs
its 3 x 500 trees on a batch of only 46 rows (one per nationality). sklearn's predict calls every tree from Python,
about 36 microseconds a call whatever the batch size: 318,000 calls and 11.5 seconds for one 212-day roll. Here the
nodes of all 1,500 trees sit in flat arrays, every tree takes one step down per numpy operation, and rows that have
reached a leaf drop out of the walk.

    fast = FastDepartureEnsemble(ensemble)                        # once, from the fitted DepartureEnsemble
    rate = fast.predict(tables, days, origins, overnight, series)   # the ensemble's call, the ensemble's numbers

What sklearn does at a node, reproduced here (HistGradientBoosting, raw data):
    numeric node:      value <= threshold -> left, else right;  NaN -> the node's missing direction
    categorical node:  category in the node's left bitset -> left, else right;
                       NaN or a category unseen at fit -> the node's missing direction
A tree's leaf values already include the learning rate; the model's prediction is its baseline plus the sum over
trees; the ensemble clips each model to 0-1 and averages (DepartureModel / DepartureEnsemble in departure_model.py).

check_against_sklearn() compares the two predictions on every row of a roll.
"""
import numpy as np

from stage3_hotels.departure_features import departure_features

BITS_PER_WORD = 32            # sklearn's category bitsets: 8 words of 32 bits, so categories 0-255
MAX_CATEGORY = 255


class FlatTrees:
    """
    Fitted HistGradientBoostingRegressors (one or several, same features) as flat node arrays, global node ids
    across all their trees. Several models are walked together (one set of numpy operations a level instead of
    one per model) and predict() returns one row of predictions per model.
    """

    def __init__(self, models):
        predictors, self.model_of_tree = [], []
        for number, model in enumerate(models):
            trees = [iteration[0] for iteration in model._predictors]       # one tree per iteration (one output)
            predictors.extend(trees)
            self.model_of_tree.extend([number] * len(trees))
        self.model_of_tree = np.array(self.model_of_tree)
        self.n_models = len(models)
        self.n_trees = len(predictors)
        self.baselines = np.array([float(np.ravel(model._baseline_prediction)[0]) for model in models])

        raw = np.concatenate([p.nodes for p in predictors])
        sizes = [len(p.nodes) for p in predictors]
        first_node = np.cumsum([0] + sizes)                                 # where each tree's nodes start
        self.root = first_node[:-1].astype(np.int32)
        self.max_depth = int(raw["depth"].max())
        offsets = np.repeat(self.root, sizes)                               # child ids made global

        self.feature = raw["feature_idx"].astype(np.int32)
        self.threshold = raw["num_threshold"].astype(np.float64)
        self.left = (raw["left"] + offsets).astype(np.int32)
        self.right = (raw["right"] + offsets).astype(np.int32)
        self.missing_left = raw["missing_go_to_left"].astype(bool)
        self.is_leaf = raw["is_leaf"].astype(bool)
        self.value = raw["value"].astype(np.float64)
        self.is_categorical = raw["is_categorical"].astype(bool)

        # categorical nodes as lookup tables: [bitset, category] -> goes left; [feature, category] -> seen at fit
        # (the models were fit on the same rows, so the first model's bins serve all of them)
        bitsets = [p.raw_left_cat_bitsets for p in predictors]
        bitset_offsets = np.repeat(np.cumsum([0] + [len(b) for b in bitsets])[:-1], sizes)
        left_bits = np.concatenate(bitsets) if sum(len(b) for b in bitsets) else np.zeros((1, 8), np.uint32)
        self.bitset = np.where(self.is_categorical, raw["bitset_idx"] + bitset_offsets, 0).astype(np.int32)
        self.goes_left = unpack_bitsets(left_bits)
        known_bits, feature_to_known = models[0]._bin_mapper.make_known_categories_bitsets()
        known = unpack_bitsets(known_bits)
        self.known = np.zeros((self.feature.max() + 1, known.shape[1]), bool)
        for feature, row in enumerate(feature_to_known):
            if row >= 0:
                self.known[feature] = known[row]

    def predict(self, X):
        """Each model's prediction for each row of X (rows x features, float, NaN allowed): [models x rows]."""
        n_rows, n_features = X.shape
        flat_X = np.ascontiguousarray(X, dtype=np.float64).ravel()

        # one walker per (tree, row); a walker at a leaf adds the leaf's value to its model's row and leaves the set
        tree_of = np.repeat(np.arange(self.n_trees), n_rows)
        row_of = np.tile(np.arange(n_rows, dtype=np.int32), self.n_trees)
        slot_of = (self.model_of_tree[tree_of] * n_rows + row_of).astype(np.int32)   # (model, row) as one index
        node = self.root[tree_of]
        total = np.zeros(self.n_models * n_rows)
        for _ in range(self.max_depth + 1):
            at_leaf = self.is_leaf[node]
            if at_leaf.any():
                total += np.bincount(slot_of[at_leaf], weights=self.value[node[at_leaf]], minlength=len(total))
                keep = ~at_leaf
                node, row_of, slot_of = node[keep], row_of[keep], slot_of[keep]
            if len(node) == 0:
                break
            feature = self.feature[node]
            x = flat_X[row_of * n_features + feature]
            missing = np.isnan(x)
            go_left = x <= self.threshold[node]

            categorical = self.is_categorical[node]
            if categorical.any():
                go_left_cat, unseen = self.category_goes_left(x[categorical], feature[categorical], node[categorical])
                go_left[categorical] = go_left_cat
                missing[categorical] |= unseen
            go_left = np.where(missing, self.missing_left[node], go_left)
            node = np.where(go_left, self.left[node], self.right[node])
        return self.baselines[:, np.newaxis] + total.reshape(self.n_models, n_rows)

    def category_goes_left(self, x, feature, node):
        """For categorical nodes: does the row's category go left; and is it NaN or unseen at fit (missing direction)."""
        category = np.where(np.isnan(x), 0, x).astype(np.int64)
        out_of_range = (category < 0) | (category > MAX_CATEGORY)
        category = np.clip(category, 0, MAX_CATEGORY)
        unseen = np.isnan(x) | out_of_range | ~self.known[feature, category]
        return self.goes_left[self.bitset[node], category], unseen


def unpack_bitsets(bitsets):
    """sklearn's bitsets [n x 8 words of 32 bits] as a boolean table [n x 256]: is category c set."""
    bits = np.arange(BITS_PER_WORD, dtype=np.uint32)
    table = (bitsets[:, :, np.newaxis] >> bits) & 1                     # [n, word, bit]
    return table.reshape(len(bitsets), -1).astype(bool)


class FastDepartureEnsemble:
    """The DepartureEnsemble's predict, with its models' trees flattened and the features built once per call."""

    def __init__(self, ensemble):
        self.flat = FlatTrees([model.trees for model in ensemble.models])

    def predict(self, tables, days, origins, overnight, series):
        features = departure_features(tables, days, origins, overnight, series).to_numpy(dtype=np.float64)
        rates = np.clip(self.flat.predict(features), 0, 1)                 # each model clipped, as the ensemble does
        return rates.mean(axis=0)


def check_against_sklearn(ensemble, features):
    """The largest difference between sklearn's and the flat walk's prediction, per model, on a feature table."""
    X = features.to_numpy(dtype=np.float64)
    fast = FlatTrees([model.trees for model in ensemble.models]).predict(X)
    differences = []
    for number, model in enumerate(ensemble.models):
        slow = model.trees.predict(X)
        differences.append(float(np.abs(slow - fast[number]).max()))
    return differences
