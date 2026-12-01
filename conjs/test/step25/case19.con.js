// ${a.b.c}、初めの語の ${f} と ${obj.method}、"${cmd}"、環境変数の $NAME（docs/dev/CONJS-SHELL-PLAN.md の 22 節）
class Tagger {
  constructor(tag) { this.tag = tag; this.inner = { name: "n2" }; }
  run(args, input, output) {
    for (const l of input) output.push(`${this.tag}:${l}`);
    output.push(`${this.tag}:${args.join(",")}`);
  }
}
const t = new Tagger("T");
function up(args, input, output) { for (const l of input) output.push(l.toUpperCase()); }
// メンバー（ないメンバーは undefined）
$ echo ${t.tag} ${t.inner.name} ${t.nope}
const s = "in";
// メソッドは this を保つ。1 つだけでも、パイプの中でも
$ ${t.run} a b <$ [s]
$ echo hey | ${t.run} p | ${up}
// 引用符で囲んだ ${...} は文字列なので、外部コマンド
const cmd = "echo";
$ "${cmd}" quoted
// 関数でない値は TypeError
try {
  $ ${t.tag}
} catch (e) {
  console.log(e.name, e.message);
}
// 環境変数：引用符の外と "..." の中で読み、'...' の中では読まない。値は 1 つの語。CONJS_TEST_SET は run_case.sh が置く「a b」
// （HOME や PATH は、Windows の Git Bash が、MSYS のプログラムとネイティブのプログラムに違う形で渡すので使わない。shima3/conma#126）
$ sh -c 'test "$1" = "$2" && echo same "$1"' sh $CONJS_TEST_SET "$CONJS_TEST_SET"
$ sh -c 'test "$1" = "$2/x_old" && echo joined' sh "$CONJS_TEST_SET/x"_old $CONJS_TEST_SET
$ echo '$CONJS_TEST_SET' \$CONJS_TEST_SET
// ConJS のコードの $NAME：文字列か undefined（F2）
console.log(typeof $CONJS_TEST_SET, $CONJS_TEST_SET === `${$CONJS_TEST_SET}`, $CONJS_TEST_NOT_SET, $CONJS_TEST_NOT_SET ?? "default");
let v;
$ sh -c 'echo "$CONJS_TEST_SET"' >$ [v]
console.log(v === $CONJS_TEST_SET);
// ない環境変数は、その行の Error
try {
  $ echo $CONJS_TEST_NOT_SET
} catch (e) {
  console.log(e.message);
}
