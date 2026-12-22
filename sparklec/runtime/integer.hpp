// For d > 0, x = d*q+r with 0 <= r < d. Avoid evaluating d*q near INT_MIN.
template<class T> T sparkle_div(T x, T d, const char* site) {
    if (d <= 0) throw std::domain_error(std::string(site) + ": expected positive divisor");
    return x/d - (x%d < 0);
}
template<class T> T sparkle_rem(T x, T d, const char* site) {
    if (d <= 0) throw std::domain_error(std::string(site) + ": expected positive divisor");
    T r = x%d;
    return r < 0 ? r+d : r;
}
