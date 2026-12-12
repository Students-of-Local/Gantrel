"""Render only after the bundled BOSL2 data helpers pass their assertions."""
import subprocess
from pathlib import Path

import pytest


@pytest.mark.parametrize("case", [
    """
    before = hashmap(hashsize=1, items=[["a",1], ["b",2]]);
    after = before("a",3);
    assert(after("a")==3 && after("b")==2 && len(after())==2 && before("a")==1);
    """,
    """
    before = hashmap(items=[[-1,"a"]]);
    added = before(-2,"b");
    after = added(-1,"c");
    removed = after(del=-1);
    assert(before(-1)=="a" && added(-2)=="b" && after(-1)=="c");
    assert(is_undef(removed(-1)) && removed(-2)=="b" && len(removed())==1);
    """,
    """
    empty = hashmap(items=[]);
    one = empty("a",1);
    same = one(additems=[]);
    assert(empty()==[] && same()==one());
    """,
    """
    collect = function(i,x) [each x,i];
    assert(for_n([1:2:5],[],collect)==[1,3,5]);
    assert(for_n([5:-2:1],[],collect)==[5,3,1]);
    assert(for_n([0:0.1:0.3],[],collect)==[each [0:0.1:0.3]]);
    assert(for_n(0,[],collect)==[] && for_n(3,[],collect)==[0,1,2]);
    """,
    """
    for (v = [[2,0,9999], [2,1,0], [2,12,234], [2,99,9999], [3,0,0]])
        assert(version_to_list(version_to_num(v))==v);
    assert(version_cmp(2.01, "2.1.0")==0 && version_cmp([2,0,787], 2.01)<0);
    """,
    """
    // Supply known support levels even on interpreters without this extension.
    $_SUPPORTED_FEATURE = true;
    function supported_feature(level) = level;
    assert(!supports(0) && supports(1) && supports(2) && !supports(1,2));
    """,
    """
    pair = [[1,2]];
    assert(struct_val(pair,[1,2],"missing")=="missing" && struct_remove(pair,[[1,2]])==pair);
    both = struct_set([], [1,2,[1,2],3]);
    assert(struct_set(pair,[1,2],3)==both && struct_val(both,[1,2])==3);
    assert(struct_remove(both,[[1,2]])==pair && struct_remove(both,1)==[[[1,2],3]]);
    assert(struct_set(both,[1,2],4,grow=false)==[[1,2],[[1,2],4]]);
    assert(struct_val(struct_set(both,[1,99]),1)==99);
    assert(struct_val(struct_set(both,[1,2],_UNDEF),[1,2])==_UNDEF);
    // rounding.scad clears fields through the intentional bulk form.
    assert(struct_set([["cut",1]],["cut",undef])==[["cut",undef]]);
    """,
    """
    a = hashmap(hashsize=1,items=[[1,2]]);
    b = a([1,2],3);
    assert(is_undef(a([1,2])) && b(1)==2 && b([1,2])==3);
    """,
    """
    values = sort([1,"a","b"]);
    assert(binsearch(1,values)==0 && binsearch("b",values)==2 && is_undef(binsearch(2,values)));
    """,
    """
    a = hashmap(hashsize=1, items=[["a",1],["b",2],["a",3]]);
    assert(a("a")==3 && a("b")==2 && len(a())==2);
    gone = a(del="a");
    assert(is_undef(gone("a")) && gone()==[["b",2]]);
    """,
    """
    a = hashmap(hashsize=1, items=[[1,2],[[1,2],"keep"],[-1,"old"]]);
    b = a(additems=[[1,3],[-1,"new"],[1,4]]);
    assert(a(1)==2 && b(1)==4 && b(-1)=="new" && b([1,2])=="keep" && len(b())==3);
    gone = b(del=1);
    assert(is_undef(gone(1)) && gone([1,2])=="keep" && len(gone())==2);
    for (n=[1,2,17,127]) {
        origin = hashmap(hashsize=n, items=[["other",3]]);
        pairs = [for (i=[0:119]) [i%15-7,i]];
        linear = reduce(function(h,p) h(p[0],p[1]),pairs,origin);
        batched = origin(additems=pairs);
        assert(linear()==batched() && len(batched())==16);
    }
    """,
    """
    assert(version_to_list("2")==[2,0,0] && version_to_str("2.1")=="2.1.0");
    assert(version_cmp("2.1",[2,1,0])==0 && version_to_list("2.1.3.4")==[2,1,3]);
    bosl_required("2.0");
    """,
    """
    assert(is_undef(binsearch(undef,[])));
    assert(is_undef(binsearch(1,[],cmp=function(a,b) assert(false) 0)));
    """,
    """
    for (r=[idx([]), idx([1,2],step=-1)])
        assert(for_n(r,42,function(i,x) assert(false) x)==42);
    """
], ids=["collision", "negative", "empty", "ranges", "version", "support", "struct", "pair", "mixed",
        "constructor-duplicates", "batch-duplicates", "short-version", "empty-search", "empty-range"])
def test_bosl2_data(tmp_path, openscad, case):
    result, mesh = render(tmp_path, openscad, case)
    assert result.returncode == 0 and mesh.is_file() and mesh.stat().st_size > 0, result.stderr


@pytest.mark.parametrize(("case", "reason"), [
    ('bosl_required("2.1");', "BOSL 2.1.0 or better is required"),
    ("echo(for_n([1:0:3],42,function(i,x) x+1));", "Assertion"),
    ("bosl_required(2.01);", "BOSL 2.1.0 or better is required"),
    ("echo(hashmap(hashsize=0)());", "hashsize > 0"),
    ('s=[[1,99],[[1,2],3]]; echo(struct_set(s,[1,2],struct_val(s,"missing")));',
     "Undefined value for a single struct key"),
    ("echo(struct_set([], [[1,2],3,[1,2],4]));", "Duplicate key"),
    ("echo(struct_set([[1,2]], [1,2], 3, grow=false));", "Unknown or bad key"),
])
def test_bosl2_rejects_invalid_data(tmp_path, openscad, case, reason):
    result, _ = render(tmp_path, openscad, case)
    assert result.returncode != 0 and reason in result.stderr, result.stderr


def render(tmp_path, openscad, case):
    library = Path(__file__).resolve().parents[1] / "vendor" / "BOSL2"
    src = tmp_path / "data.scad"
    src.write_text(f"include <{library}/std.scad>\ninclude <{library}/fnliterals.scad>\n"
                   + case + "\ncube(1);\n")
    mesh = tmp_path / "pass.stl"
    result = subprocess.run([openscad, "--hardwarnings", "-o", mesh, src],
                            capture_output=True, text=True, timeout=30)
    return result, mesh
