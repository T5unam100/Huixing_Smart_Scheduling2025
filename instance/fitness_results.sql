/*
 Navicat Premium Data Transfer

 Source Server         : localhost_3306
 Source Server Type    : MySQL
 Source Server Version : 90200 (9.2.0)
 Source Host           : localhost:3306
 Source Schema         : smart_scheduler

 Target Server Type    : MySQL
 Target Server Version : 90200 (9.2.0)
 File Encoding         : 65001

 Date: 29/03/2025 10:58:04
*/

SET NAMES utf8mb4;
SET FOREIGN_KEY_CHECKS = 0;

-- ----------------------------
-- Table structure for fitness_results
-- ----------------------------
DROP TABLE IF EXISTS `fitness_results`;
CREATE TABLE `fitness_results`  (
  `fitness_result_id` int NOT NULL AUTO_INCREMENT,
  `session_id` int NOT NULL,
  `teacher_time_fitness` float NOT NULL,
  `class_time_fitness` float NOT NULL,
  `classroom_fitness` float NOT NULL,
  `resource_utilization` float NOT NULL,
  `classroom_usage` float NOT NULL,
  `capacity_usage` float NOT NULL,
  `time_usage` float NOT NULL,
  `total_fitness` float NOT NULL,
  `ai_analysis_result` varchar(10000) CHARACTER SET utf8mb4 COLLATE utf8mb4_0900_ai_ci NOT NULL,
  `created_at` datetime NULL DEFAULT NULL,
  `updated_at` datetime NULL DEFAULT NULL,
  PRIMARY KEY (`fitness_result_id`) USING BTREE,
  INDEX `session_id`(`session_id` ASC) USING BTREE,
  CONSTRAINT `fitness_results_ibfk_1` FOREIGN KEY (`session_id`) REFERENCES `scheduling_session` (`id`) ON DELETE RESTRICT ON UPDATE RESTRICT
) ENGINE = InnoDB AUTO_INCREMENT = 2 CHARACTER SET = utf8mb4 COLLATE = utf8mb4_0900_ai_ci ROW_FORMAT = Dynamic;

-- ----------------------------
-- Records of fitness_results
-- ----------------------------
INSERT INTO `fitness_results` VALUES (1, 1, 0.968, 0.97, 0.926667, 0.883588, 0.926667, 0.883588, 0.883588, 0.937064, '基于学校本次排课结果评估指标分析，我提供以下优化建议：\n\n1. 整体评分(93.7%)表现优秀：\n   - 各项指标均处于优秀水平，排课系统运行良好\n   - 寻找维持高水平的方法和机制，确保长期稳定\n   - 建立指标监控系统，防止出现任何下滑\n\n2. 班级时间适应度(97.0%)、教师时间适应度(96.8%)极为优秀：\n   - 保持当前时间安排的核心原则和方法\n   - 记录成功经验，形成标准化操作流程\n   - 收集教师和学生的具体满意度反馈，保持满意度水平\n   - 关注少数可能存在的特殊情况，确保全面覆盖\n   - 探索在保持当前水平基础上的极致优化路径\n\n3. 教室使用适应度(92.7%)表现优异：\n   - 维持教室资源分配的有效策略\n   - 分析教室使用模式，形成最佳实践指南\n   - 确保各类型课程与教室特性的精准匹配\n   - 保持教室使用反馈渠道畅通，及时响应变化需求\n\n4. 资源利用率(88.4%)表现良好，有提升空间：\n   - 在保持各适应度指标的前提下，进一步提高资源利用率\n   - 分析资源使用的最佳时段分布\n   - 建立教室资源使用计划的优化算法\n   - 探索多功能教室的灵活使用方法\n   - 定期评估资源分配方案，寻找边际改进机会\n\n建议重点关注资源利用率指标的优化，通过精细化管理，在不影响其他排课质量的条件下，进一步提升资源使用效率，将整体排课水平推向更高境界。', '2025-03-29 18:55:59', '2025-03-29 18:55:59');

SET FOREIGN_KEY_CHECKS = 1;
