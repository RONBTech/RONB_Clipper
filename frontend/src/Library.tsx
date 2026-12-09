import {Composer} from "./Composer";
import {JobList} from "./Jobs";
import {VStack} from "@astryxdesign/core/VStack";

export function Library() {
  return <VStack gap={6}><Composer /><JobList /></VStack>;
}
