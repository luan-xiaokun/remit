import python
import semmle.python.Concepts
import semmle.python.dataflow.new.DataFlow

from Http::Client::Request r, DataFlow::Node n
where n = r.getAUrlPart()
select r.getLocation().getFile().getRelativePath(),
       r.getLocation().getStartLine(), r.getLocation().getStartColumn(),
       r.getLocation().getEndLine(), r.getLocation().getEndColumn(), "url-part",
       n.getLocation().getFile().getRelativePath(),
       n.getLocation().getStartLine(), n.getLocation().getStartColumn(),
       n.getLocation().getEndLine(), n.getLocation().getEndColumn()
