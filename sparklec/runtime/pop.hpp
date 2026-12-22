template<class A> typename A::value_type sparkle_pop_back(A& a, const char* site) {
    if (a.empty()) throw std::out_of_range(std::string(site) + ": pop empty vector");
    typename A::value_type x = a.back();
    a.pop_back();
    return x;
}
template<class Q> typename Q::value_type sparkle_pop_top(Q& q, const char* site) {
    if (q.empty()) throw std::out_of_range(std::string(site) + ": pop empty heap");
    auto x = q.top();
    q.pop();
    return x;
}
