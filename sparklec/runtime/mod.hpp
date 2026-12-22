template<int P> struct sparkle_mod {
    // v < P < 2^31. Addition fits in unsigned, multiplication in unsigned long long.
    unsigned v;
    sparkle_mod() : v(0) {}
    explicit sparkle_mod(long long x) {
        int r = int(x % P);
        v = unsigned(r < 0 ? r+P : r);
    }
    static sparkle_mod raw(unsigned x) { sparkle_mod a; a.v = x; return a; }
    sparkle_mod operator+(sparkle_mod b) const {
        unsigned x = v+b.v;
        return raw(x >= P ? x-P : x);
    }
    sparkle_mod operator-(sparkle_mod b) const {
        return raw(v < b.v ? v+P-b.v : v-b.v);
    }
    sparkle_mod operator*(sparkle_mod b) const { return raw(unsigned(1ULL*v*b.v % P)); }
    sparkle_mod& operator+=(sparkle_mod b) { return *this = *this + b; }
    sparkle_mod& operator-=(sparkle_mod b) { return *this = *this - b; }
    sparkle_mod& operator*=(sparkle_mod b) { return *this = *this * b; }
    bool operator==(const sparkle_mod&) const = default;
    friend std::istream& operator>>(std::istream& in, sparkle_mod& a) {
        long long x;
        if (in >> x) a = sparkle_mod(x);
        return in;
    }
    friend std::ostream& operator<<(std::ostream& out, sparkle_mod a) { return out << a.v; }
};
