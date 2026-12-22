# 给 sparkle 写一个库

**库根是一个目录，模块是一个文件，组件是一份有私有状态的算法实现。** 导入只建立名字和依赖关系，不执行构造函数。一份模块可以被很多文件导入；每次实际执行组件构造，都会得到一份独立状态。

## 1. 最小例子：与 Nitori 无关的计数器

另建一个项目，不必修改编译器目录：

~~~text
mine/
    sparkle.toml
    lib/
        stats.sparkle
    main.sparkle
~~~

`sparkle.toml`：

~~~toml
[libraries]
lab = "lib"
~~~

`lib/stats.sparkle`：

~~~text
pub component Counter[T](start: T):
    var value = start

    pub fn add(delta: T) writes value:
        value += delta

    pub fn get() -> T = value
~~~

`main.sparkle`：

~~~text
import lab.stats as s

read cases
repeat cases:
    read start: i64, delta: i64
    var x = s.Counter(start)
    let y = s.Counter(start)
    x.add(delta)
    print x.get(), y.get()
~~~

从 sparkle 编译器目录运行（把路径换成实际目录）：

~~~bash
printf '2\n10 5\n3 -8\n' | python3 -B sparkle.py /path/to/mine/main.sparkle --deps --run
# 15 10
# -5 3
~~~

由 `start` 推断出 `T=i64`。改为 `y.add(delta)` 会在编译期失败，直接读 `x.value` 也不合法。把两个实例移到循环外，状态才会跨测试保留。声明点决定词法作用域，执行次数决定构造次数。

## 2. 如何找到一个文件

1. 从**入口源文件**所在目录向上取最近的一份 `sparkle.toml`，只读其中的 `[libraries]`，路径相对于该文件。没有用户级搜索目录，不读取库内的第二份项目配置，不运行安装脚本。所有跨包依赖都由入口项目显式提供。
2. 也可用 `--lib lab=/absolute/path/to/lib`，相对路径按命令行当前目录解释。可指定多个根；不同路径占用同一根名会报错。项目可以把同一个库改名为 `kit`，只需更改根映射和外部导入。
3. `import lab.math.stats as s` 查找根下的 `math/stats.sparkle`；省略 `as s` 时别名是 `stats`。库内部用 `import .helper` 找同一目录的 `helper.sparkle`，或 `import .sub.helper` 找子目录。入口不允许相对导入。模块解析后的真实路径不能跑出该库根。
4. 导入必须在声明、语句之前。拒绝重复别名，禁止同一作用域遮蔽名字。依赖先于使用者编译，菱形依赖按规范化文件路径去重；循环导入给出路径链。每次编译重新读取源码，不跨编译缓存实例或符号。
5. `--deps` 把实际加载的模块按依赖在先的顺序输出到 stderr。它不是一份打包清单。入口只递归加载显式导入的文件；**不做普通函数的可达性裁剪**，被导入文件中的普通函数会生成代码，组件体按实例化点生成。

例如，把 [Nitori](packages/nitori/) 单独复制到另一个项目的 `vendor/structures`，用 `kit = "vendor/structures"` 映射；入口改为 `import kit.difference as d`。库内的 `import .fenwick as fw` 不必改名。[迁移测试](test_modules.py) 在临时目录用分离出来的编译器和库验证了这件事。

## 3. 名字与接口

- 每个库文件有独立名字空间。库顶层只放 `type F = mod(...)`、`record`、`fn`、`component`；默认私有，显式 `pub` 才对直接导入者可见。没有自动重导出、通配导入、可执行的模块初始化或可写全局量。
- `alias.f(x)` 调用函数；`alias.Point(x,y)` 构造记录；`alias.Point` 可用在参数、返回值、`vec(...)` 等类型位置。不同文件的同形记录是不同类型，不能混传；模类型按模数等价。公开签名不能直接暴露私有记录。
- 声明按源码顺序可见。普通函数可直接自递归，组件只能看见定义处已有的声明、显式传入的数据和策略，不能碰巧捕获使用者的同名变量。没有互递归、递归组件或隐式前置声明。
- 对公开函数仍执行原有借用检查，例如 `pub fn transform(a: int[]) writes a:` 需要 `m.transform(edit(a))`。数组不能靠参数和外部可变捕获重复访问。细节见[语言设计](DESIGN.md)。

[仿射策略模块](problems/shared/affine.sparkle) 展示了导出模类型、记录、构造器辅助函数和策略。它没有导入任何容器，也不知调用者是队列还是线段树。

## 4. 组件与策略

~~~text
pub component Seg[T](values: T[], unit: T, join: fn(T, T) -> T):
    # 初始化和私有状态
    # 普通 fn 是私有辅助函数；pub fn 是可见方法
~~~

这是[完整线段树](packages/nitori/segment.sparkle)的声明。调用者写 `var st = ds.Seg(a, af.identity(), af.join)`。

- **数据参数**：允许 `int/i64/bool`、模类型、定长记录及这些值的一维数组。标量和记录按值保存。数组必须是具名数组，只在初始化期只读借用；方法不可再访问构造数组。需要独立存储时写 `var data = copy(values)`，或像 Seg 那样分配并逐项建立摘要。没有隐式深拷贝。
- **类型变量**：从非策略参数按声明顺序绑定，后续参数须与绑定相容；标量允许 `int → i64`，数组不做元素转换。不能只靠策略返回值推断。操作需求在具体实例化时检查；不是每个 `T` 都支持 `T(0)`、加法或减法。
- **策略**：传具名函数或模块公开函数，形参与返回定长值类型必须精确匹配。策略不能声明写入、读取可变捕获或直接自递归。编译器不会证明结合律、单位元或作用顺序，也不会保证策略总是结束或为 O(1)。
- **状态**：用 `let` 或 `var` 在入口、函数、分支、循环或另一组件内部构造实例。可在内部构造其他组件，见 [RangeAdd](packages/nitori/difference.sparkle)。组件实例不能复制、赋值、返回、存入数组或作为普通函数实参。它们不是运行期的通用对象。
- **执行时机**：组件初始化不能读写 I/O，可以有 `require`、局部计算和循环。方法可显式声明 `writes io`。未实例化的组件只检查声明及构造签名，不能仅凭成功导入判断其所有类型组合都可用。

## 5. 把写权限限制在实例边界

~~~text
import nitori.dsu
var sets = dsu.Rollback(6)

fn connect(u: int, v: int) writes sets:
    sets.merge(u, v)

connect(1, 4)
print sets.same(1, 4)
~~~

`merge` 声明 `writes parent, history`，调用者只声明 `writes sets`。内部字段的写权限投影到接收者；`io` 仍是 `io`，可写数组实参仍对应实际传入的根。嵌套组件逐层执行相同规则，改变私有字段布局不影响外部签名。

这与嵌套表达式的规则一致：有写入的调用只能独立成句或独占赋值、声明的右侧。需要使用 `merge` 的布尔结果时先写 `let changed = sets.merge(a,b)`，不能写 `if sets.merge(a,b):`。只读方法可嵌套调用；`let` 实例禁止改变自身状态，并不等价于禁止一切 I/O。

## 6. 编译器边界

| 职责 | 源码 | 不负责什么 |
| --- | --- | --- |
| 缩进、声明、签名语法 | [syntax.py](sparklec/syntax.py) | 不查找文件，不执行源代码 |
| 库根、导入边、依赖顺序 | [modules.py](sparklec/modules.py) | 不生成 C++，不登记算法 |
| 可见性、名字与写入根 | [symbols.py](sparklec/symbols.py) | 不按方法名解释效果 |
| 泛型和策略绑定 | [components.py](sparklec/components.py) | 不识别任何特定数据结构 |
| 构建上下文、模块与实例组织 | [compiler.py](sparklec/compiler.py) | 不保存跨项目全局状态 |
| 表达式、控制流、借用与效果检查、降级 | [lowering.py](sparklec/lowering.py) · [schedule.py](sparklec/schedule.py) | 不读取库根，不猜算法契约 |
| C++ 名字、函数头、翻译单元与基础运行时 | [backend.py](sparklec/backend.py) · [runtime/](sparklec/runtime/) | 不嵌入 Nitori 的实现 |

当前选择源码级静态实例化：每个构造点有独立的内部名字、存储和局部函数。一个循环内的同一构造点只生成一次代码，但每轮执行初始化；两个相同类型的构造点可能产生重复代码。没有为了缩短编译器或生成物把库塞回后端。后续若要共享代码，可保持上述可见性、数据生命周期和效果契约不变，另行设计后端。

Python API：`from sparklec import Compiler, Diagnostic`。用 `Compiler().compile_file(path)` 启用项目解析；`Compiler(libraries={"kit": path}).compile(source)` 对内存文本只使用显式库根。两者返回 C++ 字符串；成功后可读 `dependencies` 和 `notes`。没有远程依赖下载、版本解算、二进制 ABI 或 C++ 插件机制。
