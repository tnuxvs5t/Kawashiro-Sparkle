template<class T>
void sparkle_print(const std::vector<T>& a) {
    for (size_t i = 0; i < a.size(); ++i) {
        if (i) std::cout << ' ';
        std::cout << a[i];
    }
    std::cout << '\n';
}
