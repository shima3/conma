// 環境変数の名前の大文字と小文字（docs/dev/CONJS-SHELL-PLAN.md の 22 節）：Windows（環境変数 OS が Windows_NT）では区別しない。
// run_all.sh が、Conjs_Test_Mixed を置き、OS を Windows_NT にして、また OS を消して動かす
console.log($CONJS_TEST_MIXED, $Conjs_Test_Mixed, $conjs_test_mixed);
try {
  $ echo $CONJS_TEST_MIXED
} catch (e) {
  console.log(e.message);
}
