template<class A>
decltype(auto) sparkle_at(A& a, int i, const char* site) {
    if (i < 0 || size_t(i) >= a.size())
        throw std::out_of_range(std::string(site) + ": index " +
            std::to_string(i) + " outside [0," + std::to_string(a.size()) + ")");
    return a[size_t(i)];
}
