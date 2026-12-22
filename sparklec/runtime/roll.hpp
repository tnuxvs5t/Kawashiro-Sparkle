// Compute p before committing p-K: this is the last possible reader of p-K.
// No speculative reads outside the requested range. The tail is flushed once.
template<int K, bool Reverse, class T, class Eval>
void sparkle_roll(std::vector<T>& a, int lo, int hi, const char* site, Eval eval) {
    static_assert(1 <= K && K <= 64);
    if (lo >= hi) return;
    if (lo < 0 || size_t(hi) > a.size())
        throw std::out_of_range(std::string(site) + ": invalid step range");
    std::array<T, K> pending{};
    auto index = [&](int p) { return Reverse ? hi-1-p : lo+p; };
    const int n = hi-lo;
    for (int p = 0; p < n; ++p) {
        T value = eval(index(p));
        if (p >= K) a[index(p-K)] = pending[p%K];
        pending[p%K] = value;
    }
    for (int p = std::max(0, n-K); p < n; ++p)
        a[index(p)] = pending[p%K];
}
